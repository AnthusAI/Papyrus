"""A Concept's public page, and whether a tag of it shows on a live Story.

A Story page shows a Concept as a tag only when the Concept is accepted and a published ``wiki_page`` Item carries the Concept's ``entityKey`` (the bare slug of an
editor Concept, the whole node key of any other kind): ``projection/site_relations.py`` reads exactly that. Everything here answers from stored data (the Story's
relations by index, the published wiki pages by index), never from a fetch of the live site.

* ``tag_report`` says, for one Concept, whether its tag shows and, when it does not, why in words and which command fixes it.
* ``story_tag_report`` does it for every Concept tag of a Story; the concepts checklist step passes only when one of them shows.
* ``publish_concept_page`` makes and publishes the page of an editor Concept, as the site (content-actions holds the rights the editor's token lacks). It is what
  ``knowledge concepts set-page --set yes`` and a tag of a page-less Concept run. A Concept an editor set to "no page" is left alone and the answer says so.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from .concept_link_predicates import CONCEPT_LINK_PREDICATES
from .projection.site_relations import concept_entity_key

ACCEPTED = "accepted"
EDITOR_CONCEPT_KIND = "editor_concept"
SET_PAGE_COMMAND = "papyrus knowledge concepts set-page {key} --set yes"


def page_key_of(node: dict[str, Any]) -> str | None:
    """The ``entityKey`` the Concept's page carries."""
    return concept_entity_key(node.get("nodeKey") or node.get("lineageId"))


def declined(node: dict[str, Any]) -> bool:
    """True when the Concept has been given no page: an editor took it away, or (with no editor decision) the extractor answered no."""
    from .knowledge_snapshot.page_answer import decode_page_answer, page_override

    override = page_override(node)
    if override is not None:
        return override is False
    answer = decode_page_answer(node.get("pageAnswer"))
    return answer is not None and answer.answer is False


def tag_report(node: dict[str, Any], page_keys: set[str]) -> dict[str, Any]:
    """``{"nodeKey", "name", "shows", "why", "fix"}``: does a tag of this Concept show on the live Story page, and if not, why and which command fixes it."""
    key = str(node.get("nodeKey") or "")
    name = str(node.get("displayName") or key)
    row: dict[str, Any] = {"nodeKey": key, "name": name, "shows": False, "why": "", "fix": ""}
    entity = page_key_of(node)
    if node.get("status") != ACCEPTED:
        row["why"] = f"{name} is {node.get('status') or 'not accepted'}; only an accepted Concept shows as a tag."
    elif not entity:
        row["why"] = f"{name} has no page address; a Concept's node key looks like kind--name."
    elif entity in page_keys:
        row["shows"] = True
    elif declined(node):
        row["why"] = f"{name} was set to have no page, so its tag will not show on the live Story page."
        row["fix"] = SET_PAGE_COMMAND.format(key=key)
    elif not key.startswith(f"{EDITOR_CONCEPT_KIND}--"):
        row["why"] = f"{name} has no published page, so its tag will not show on the live Story page; pages of this kind come from the knowledge run's wiki sync."
    else:
        row["why"] = f"{name} has no published page, so its tag will not show on the live Story page."
        row["fix"] = SET_PAGE_COMMAND.format(key=key)
    return row


def story_tag_report(client: Any, lineage: str) -> list[dict[str, Any]]:
    """The ``tag_report`` of every Concept the Story is tagged with (a translation reads its original's), from the Story's relations by index and the published pages."""
    from .concept_tags import concept_page_keys
    from .item_language import translation_original

    original = None
    try:
        from .story_links import resolve_story

        story = resolve_story(client, lineage)
        original = translation_original(story, getattr(client, "tenant_id", None))
        if original:
            lineage = (resolve_story(client, original).get("lineageId")) or original
    except Exception:  # noqa: BLE001 - a Story that cannot be read has no tags to report
        pass
    rows = [row for row in client.list_by_index("semanticRelationsBySubjectState", f"item#{lineage}#current")
            if row.get("objectKind") == "semanticNode" and row.get("predicate") in CONCEPT_LINK_PREDICATES and row.get("relationState") in (None, "current")]
    ids = list(dict.fromkeys(str(row["objectId"]) for row in rows if row.get("objectId")))
    nodes = client.get_records_by_id("SemanticNode", ids) if ids else {}
    pages = concept_page_keys(client) if nodes else set()
    return [tag_report(nodes[node_id], pages) for node_id in ids if node_id in nodes]


def tags_that_show(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in reports if row["shows"]]


def checklist_words(reports: list[dict[str, Any]]) -> str:
    """Why the concepts step cannot be done, in words, naming each tag that will not show and its fix."""
    if not reports:
        return "The Story has no Concept tag. Tag it with `papyrus stories concepts link <story> --concept NAME`; make a missing Concept with `papyrus knowledge concepts create --name NAME`."
    parts = [f"{row['why']}" + (f" Fix: {row['fix']}" if row["fix"] else "") for row in reports if not row["shows"]]
    return "No tag of this Story shows on its live page. " + " ".join(parts)


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def publish_concept_page(client: Any, node: dict[str, Any], *, actor: str, publish: Callable[[dict, str, str | None], dict], section: str | None = None) -> dict[str, Any]:
    """Write and publish the page of an accepted editor Concept. ``publish`` is the site's publish of one Item (content-actions' ``publish_item_action``).

    Returns ``{"outcome": "published" | "live" | "declined", "pageKey", "path"?, ...}``. It raises ``ValueError`` in words for a Concept that cannot have a page here (not accepted,
    not an editor Concept, or an address held by another page). A Concept with no page is never taken down by this; a page already live with these words is left as it is."""
    from .knowledge_snapshot.loaders import description_state
    from .knowledge_wiki.kinds import display_name
    from .knowledge_wiki.pages import KIND_ENTITY, entity_page, front_matter_yaml
    from .knowledge_wiki.sync import PUBLISHABLE_DESCRIPTIONS, SyncPlan, UNCHANGED, apply_plan, front_matter_of, live_sources, plan_sync, wiki_lineages, working_version
    from .projection.standard.wiki import DEFAULT_WIKI_SECTION
    from .publishing import ItemFields, item_id_for, published_item_id_for, save_item
    from .knowledge_wiki.pages import comparable
    from .knowledge_snapshot.keys import slug as slugify
    from .story_reporting import story_versions
    from .wiki_stamp import REVIEW_KEY, UPDATED_KEY, WIKI_PAGE_ITEM_TYPE, review_mapping

    name = str(node.get("displayName") or node.get("nodeKey") or "")
    if node.get("status") != ACCEPTED:
        raise ValueError(f"{name} is {node.get('status') or 'not accepted'}; only an accepted Concept has a page.")
    if not str(node.get("nodeKey") or "").startswith(f"{EDITOR_CONCEPT_KIND}--"):
        raise ValueError(f"{name} is not a Concept an editor created, so its page comes from the knowledge run's wiki sync (papyrus --auth iam knowledge wiki sync).")
    if declined(node):
        return {"outcome": "declined", "pageKey": page_key_of(node), "message": f"{name} was set to have no page; give it one with {SET_PAGE_COMMAND.format(key=node.get('nodeKey'))}."}
    key = str(page_key_of(node))
    section = section or DEFAULT_WIKI_SECTION
    state, _editor = description_state(node)
    description = node.get("description") if state in PUBLISHABLE_DESCRIPTIONS else None
    from .knowledge_snapshot.builder import _aliases
    from .knowledge_snapshot.loaders import entity_node

    entity = entity_node(node)
    lineage = item_id_for(section, slugify(key))
    rows = story_versions(client, lineage)
    spec = entity_page(key=key, kind=EDITOR_CONCEPT_KIND, name=display_name(name, EDITOR_CONCEPT_KIND), aliases=list(_aliases(entity)), description=description, related=[], beat=None,
                       existing=front_matter_of(working_version(rows)) if rows else None)
    plan = plan_sync([spec], {KIND_ENTITY: section}, rows, live_sources(client, [lineage]))
    page = plan.pages[0]
    if page.note and page.action == UNCHANGED and "address taken" in page.note:
        raise ValueError(f"The address of {name}'s page is held by another page ({page.note}); rename one of the two pages.")
    if page.action != UNCHANGED:
        apply_plan(client, plan, actor=actor)
    working = working_version(story_versions(client, lineage))
    front = front_matter_of(working)
    live = client.get_record("PublishedItem", published_item_id_for(lineage))
    if live is not None and live.get("sourceItemId") == working["id"] and not page.layout_only and page.action == UNCHANGED:
        return {"outcome": "live", "pageKey": key, "itemId": working["id"], "message": f"{name} already has its page."}
    review = review_mapping("human" if state == "reviewed" else "ai", None, _today())
    stamped = {**front, REVIEW_KEY: review, UPDATED_KEY: review["on"]}
    if live is not None and comparable(front_matter_of(live)) == comparable(front) and not stamp_missing(front):
        stamped = front   # the words are the live page's words: its stamp still attests them
    save_item(client, ItemFields(type=WIKI_PAGE_ITEM_TYPE, slug=working["slug"], section=working.get("section"), front_matter_yaml=front_matter_yaml(stamped),
                                 body_markus=working.get("bodyMarkus") or "", aliases=list(working.get("aliases") or []), id=working["id"]), actor=actor)
    result = publish({"id": working["id"], "async": True}, actor, None)
    return {"outcome": "published", "pageKey": key, "itemId": working["id"], **{k: v for k, v in result.items() if k in ("changed", "versionNumber", "projection", "projected", "url", "error")}}


def stamp_missing(front: dict[str, Any]) -> bool:
    from .wiki_stamp import stamp_problems

    return bool(stamp_problems(front))
