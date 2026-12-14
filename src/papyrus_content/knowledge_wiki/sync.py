"""Plan and apply the sync of accepted entities and topics into draft wiki page Items (PPY-5629f3, PPY-db2d69).

``plan_sync`` is pure over rows: it decides, for each generated page, whether to create it, update its draft in place,
open a pending revision beside a live page, or leave it alone. ``apply_plan`` performs the plan through the normal save
path. The sync never publishes and never touches a live page: a changed description on a published page becomes a new
draft version of the same lineage (the pattern of ``save_story_version``), which the publish command later stamps and
puts live.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import yaml

from ..knowledge_snapshot.builder import PLAIN_KEY_KINDS, _aliases, _public_keys
from ..knowledge_snapshot.keys import contains_email, entity_key, kind_key, slug
from ..knowledge_snapshot.model import LINK_MONITOR, Beat, KnowledgeData
from ..knowledge_snapshot.publish_run import json_object
from ..machine_writes import RETIRED_STAGE, machine_write
from ..publishing import ItemFields, item_id_for, published_item_id_for, save_item
from ..story_reporting import save_story_version
from ..wiki_stamp import REVIEW_KEY, WIKI_PAGE_ITEM_TYPE
from .kinds import display_name, is_public_kind
from .pages import KIND_BEAT, KIND_ENTITY, KIND_SUBTOPIC, STAMP_KEYS, PageSpec, comparable, entity_page, front_matter_yaml, topic_page

ACCEPTED = "accepted"
PUBLISHABLE_DESCRIPTIONS = ("reviewed", "ai_edited")
CREATE = "create"
UPDATE = "update"
REVISE = "revise"
UNCHANGED = "unchanged"
RETIRED_KEY = "retired"
#: A wiki draft a person declined (`papyrus stories spike`). It owns no Concept key: the sync never writes to it and the publish never puts it live.
SPIKED_STAGE = "spiked"
CLASH_NOTE = "address taken by another page; nothing written"
DEFAULT_MINIMUM_SUBTOPIC_ITEMS = 30
DEFAULT_ITEMS_PER_TOPIC = 20
KEY_FIELDS = {KIND_ENTITY: "entityKey", KIND_BEAT: "topicKey", KIND_SUBTOPIC: "topicKey"}


@dataclass(frozen=True)
class PagePlan:
    action: str
    section: str
    spec: PageSpec
    lineage_id: str
    item_id: str | None
    front_matter_yaml: str
    note: str = ""
    layout_only: bool = False   # only the body template changed: the words are the same, so the new version keeps the review stamp that attests them


@dataclass(frozen=True)
class SyncPlan:
    pages: tuple[PagePlan, ...]
    warnings: tuple[str, ...] = ()

    @property
    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for page in self.pages:
            counts[f"{page.spec.kind}:{page.action}"] += 1
        return dict(sorted(counts.items()))

    @property
    def layout_only(self) -> int:
        """How many pages only had their body template changed (they keep their review stamp)."""
        return sum(1 for page in self.pages if page.layout_only)


@dataclass(frozen=True)
class TopicOptions:
    minimum_subtopic_items: int = DEFAULT_MINIMUM_SUBTOPIC_ITEMS
    items_per_topic: int = DEFAULT_ITEMS_PER_TOPIC
    url_template: str = "/topics/{slug}/"
    sections: tuple[str, ...] = ()


def front_matter_of(row: Mapping[str, Any]) -> dict[str, Any]:
    raw = json_object(row.get("metadata")).get("frontMatterYaml")
    loaded = yaml.safe_load(raw) if isinstance(raw, str) and raw.strip() else {}
    return loaded if isinstance(loaded, dict) else {}


def working_version(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The record being edited: the one marked current, the most recently touched if a muddled lineage has several."""
    pool = [row for row in rows if row.get("versionState") == "current"] or list(rows)
    return dict(max(pool, key=lambda row: (str(row.get("versionCreatedAt") or ""), int(row.get("versionNumber") or 0))))


def wiki_lineages(item_rows: Iterable[Mapping[str, Any]], section: str) -> dict[str, list[dict[str, Any]]]:
    """The wiki page Items of a section, grouped by lineage."""
    lineages: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in item_rows:
        if row.get("type") == WIKI_PAGE_ITEM_TYPE and row.get("section") == section:
            lineages[str(row.get("lineageId") or row["id"])].append(dict(row))
    return lineages


def _lineage_by_key(lineages: Mapping[str, list[dict[str, Any]]], kind: str) -> dict[str, str]:
    field = KEY_FIELDS[kind]
    found: dict[str, str] = {}
    for lineage_id, rows in lineages.items():
        working = working_version(rows)
        if working.get("stage") == SPIKED_STAGE:
            continue
        key = front_matter_of(working).get(field)
        if isinstance(key, str):
            found.setdefault(key, lineage_id)
    return found


def _plan_page(
    spec: PageSpec,
    section: str,
    lineages: Mapping[str, list[dict[str, Any]]],
    lineage_for_key: Mapping[str, str],
    published_sources: Mapping[str, str],
) -> PagePlan:
    lineage_id = lineage_for_key.get(spec.key) or item_id_for(section, spec.slug)
    rows = lineages.get(lineage_id)
    text = front_matter_yaml(spec.front_matter)
    if not rows:
        return PagePlan(CREATE, section, spec, lineage_id, None, text)
    if spec.key not in lineage_for_key and front_matter_of(working_version(rows)).get(KEY_FIELDS[spec.kind]) != spec.key:
        # The address is taken by a page this subject does not own (written by hand, or generated for another subject). Plain addresses make this
        # possible, so the sync leaves that page alone and writes nothing for this subject until one of the two is renamed.
        return PagePlan(UNCHANGED, section, spec, lineage_id, working_version(rows)["id"], text, CLASH_NOTE)
    working = working_version(rows)
    if working.get("stage") == RETIRED_STAGE:  # an undo (or a person) retired it: the sync does not bring it back
        return PagePlan(UNCHANGED, section, spec, lineage_id, working["id"], text, "retired; left down")
    same = comparable(front_matter_of(working)) == comparable(spec.front_matter) and (working.get("bodyMarkus") or "") == spec.body
    if same:
        return PagePlan(UNCHANGED, section, spec, lineage_id, working["id"], text)
    # Only the layout changed (the body template; the title, description and the rest of the front matter are the same words): the review stamp still attests
    # those words, so the new version keeps it, and a stamp-keeping publish (``wiki publish --keep-stamps``) puts it live with "Reviewed by" intact.
    working_front = front_matter_of(working)
    stamp = {name: working_front[name] for name in STAMP_KEYS if working_front.get(name) is not None}
    layout_only = comparable(working_front) == comparable(spec.front_matter) and REVIEW_KEY in stamp
    if layout_only:
        text = front_matter_yaml({**spec.front_matter, **stamp})
    live_source = published_sources.get(lineage_id)
    if live_source is not None and live_source == working["id"]:
        note = "pending revision beside the live page" + ("; layout only, the review stamp is kept" if layout_only else "")
        return PagePlan(REVISE, section, spec, lineage_id, working["id"], text, note, layout_only)
    return PagePlan(UPDATE, section, spec, lineage_id, working["id"], text, layout_only=layout_only)


def _carry(lineage_for_key: Mapping[str, str], lineages: Mapping[str, list[dict[str, Any]]], key: str):
    rows = lineages.get(lineage_for_key.get(key, ""))
    return front_matter_of(working_version(rows)) if rows else None


def data_only_lineages(data: KnowledgeData) -> set[str]:
    """Entities only monitor records mention. They count in the Knowledge Map as data and have no wiki page."""
    site = {link.node_lineage_id for link in data.links if link.confirmed and link.source != LINK_MONITOR}
    return {link.node_lineage_id for link in data.links if link.confirmed and link.source == LINK_MONITOR} - site


def eligible_nodes(data: KnowledgeData, public_kinds: Collection[str] | None = None) -> list:
    """The accepted entities that may have a public page: a public name, a kind the wiki publishes (see ``kinds``), and a page answer that is not
    no. The answer is an editor's decision, else the extractor's (``knowledge_snapshot/page_answer.py``); a concept it has not answered for keeps its page.
    A concept with no page stays accepted, filed and linkable; a page it already has stays as it is: the sync never takes a page down."""
    return [
        node
        for node in data.nodes
        if node.status == ACCEPTED and node.name.strip() and not contains_email(node.name) and is_public_kind(node.kind, public_kinds) and node.has_page
    ]


def entity_specs(data: KnowledgeData, lineages: Mapping[str, list[dict[str, Any]]], public_kinds: Collection[str] | None = None) -> list[PageSpec]:
    """A page per accepted entity of a public kind that has a public name. ``public_kinds`` is the kinds of the site's vocabulary."""
    neighbours = related_keys(data, public_kinds)
    eligible = eligible_nodes(data, public_kinds)
    keys = _public_keys(eligible)
    items_by_node: dict[str, set[str]] = defaultdict(set)
    for link in data.links:
        if link.confirmed:
            items_by_node[link.node_lineage_id].add(link.item_key)
    data_only = data_only_lineages(data)
    lineage_for_key = _lineage_by_key(lineages, KIND_ENTITY)
    specs = []
    for node in sorted(eligible, key=lambda candidate: keys.get(candidate.lineage_id, "")):
        key = keys.get(node.lineage_id)
        if not key:
            continue
        if node.lineage_id in data_only:
            continue
        usable = node.description_state in PUBLISHABLE_DESCRIPTIONS and not contains_email(node.description)
        draft = node.description_state == "draft" and bool((node.description or "").strip())
        spec = (
            entity_page(
                key=key,
                kind=slug(node.kind) or "entity",
                name=display_name(node.name, node.kind),
                aliases=_aliases(node),
                description=node.description if usable else None,
                related=sorted(neighbours.get(key, ())),
                beat=_beat_of(items_by_node.get(node.lineage_id, set()), data.beats),
                existing=_carry(lineage_for_key, lineages, key),
            )
        )
        if draft:
            spec = replace(spec, notes=(f"{key}: the description is a draft nobody has accepted; the page uses the factual line until it is reviewed",))
        legacy = entity_key(node.kind, node.name) if kind_key(node.kind) in PLAIN_KEY_KINDS else ""
        if legacy and legacy != key and legacy in lineage_for_key:
            spec = replace(spec, notes=(*spec.notes, (
                f"{key}: an older page for this concept sits at {slug(legacy)} (kind in its address). The new page is written beside it. "
                f"If the old page was ever published, retire it; its old address stops working, Papyrus keeps no redirect."
            )))
        specs.append(spec)
    return specs


def _beat_of(item_keys: set[str], beats: Sequence[Beat]) -> str | None:
    """The beat that holds most of the entity's items; ties go to the first key."""
    best, best_count = None, 0
    for beat in sorted(beats, key=lambda candidate: candidate.key):
        count = len(item_keys & beat.item_keys)
        if count > best_count:
            best, best_count = beat.key, count
    return best


def related_keys(data: KnowledgeData, public_kinds: Collection[str] | None = None) -> dict[str, list[str]]:
    """Entity key -> keys of the accepted entities it is related to by a relation an editor confirmed."""
    eligible = eligible_nodes(data, public_kinds)
    keys = _public_keys(eligible)
    related: dict[str, set[str]] = defaultdict(set)
    data_only = data_only_lineages(data)
    for relation in data.relations:
        first, second = keys.get(relation.subject_lineage_id), keys.get(relation.object_lineage_id)
        if relation.subject_lineage_id in data_only or relation.object_lineage_id in data_only:
            continue
        if relation.confirmed and first and second and first != second:
            related[first].add(second)
            related[second].add(first)
    return {key: sorted(values) for key, values in related.items()}


def topic_specs(
    data: KnowledgeData,
    lineages: Mapping[str, list[dict[str, Any]]],
    options: TopicOptions,
    *,
    descriptions: Mapping[str, str] | None = None,
    subtopics_of: Mapping[str, Sequence[tuple[Beat, str | None]]] | None = None,
    section_slug: str = "topics",
) -> list[PageSpec]:
    """A page per beat, and a page per accepted subtopic of a beat that has enough published items.

    ``subtopics_of`` maps a beat key to its accepted children (with their descriptions)."""
    published = {item.key for item in data.items}
    lineage_for_key = _lineage_by_key(lineages, KIND_BEAT)
    lineage_for_key.update(_lineage_by_key(lineages, KIND_SUBTOPIC))
    specs: list[PageSpec] = []
    for beat in sorted(data.beats, key=lambda candidate: candidate.key):
        count = len(beat.item_keys & published)
        children = [(child, text) for child, text in (subtopics_of or {}).get(beat.key, ()) if child.item_keys & published] if count >= options.minimum_subtopic_items else []
        child_pages = [(child.name, f"{beat.key}-{child.key}", options.url_template.format(slug=f"{beat.key}-{child.key}")) for child, _text in children]
        specs.append(
            topic_page(
                kind=KIND_BEAT, key=beat.key, slug=beat.key, name=beat.name, description=(descriptions or {}).get(beat.key),
                tags=[beat.key, beat.name], count=options.items_per_topic, sections=options.sections, subtopics=child_pages,
                existing=_carry(lineage_for_key, lineages, beat.key),
            )
        )
        for child, text in children:
            child_key = f"{beat.key}-{child.key}"
            specs.append(
                topic_page(
                    kind=KIND_SUBTOPIC, key=child_key, slug=child_key, name=child.name, description=text,
                    tags=[child.key, child.name], count=options.items_per_topic, sections=options.sections, parent=beat.key,
                    existing=_carry(lineage_for_key, lineages, child_key),
                )
            )
    return specs


def plan_sync(
    specs: Sequence[PageSpec],
    section_of: Mapping[str, str],
    item_rows: Iterable[Mapping[str, Any]],
    published_sources: Mapping[str, str],
) -> SyncPlan:
    """``section_of`` maps a page kind to the section it lives in; ``published_sources`` maps a lineage to the id of the
    Item row its live PublishedItem was made from. A generated page nothing generates any more is only reported: a page that
    was ever published may be indexed, so the sync never takes one down."""
    rows = list(item_rows)
    pages: list[PagePlan] = []
    warnings: list[str] = [note for spec in specs for note in spec.notes]
    seen: dict[str, set[str]] = defaultdict(set)
    for section in sorted(set(section_of.values())):
        lineages = wiki_lineages(rows, section)
        for spec in specs:
            if section_of[spec.kind] != section:
                continue
            lineage_for_key = _lineage_by_key(lineages, spec.kind)
            plan = _plan_page(spec, section, lineages, lineage_for_key, published_sources)
            pages.append(plan)
            if plan.note == CLASH_NOTE:
                warnings.append(
                    f"{section}/{spec.slug}: {spec.key} was not written because a page that is not {spec.key}'s already has this address; "
                    "that page was left as it is. Move or rename one of the two pages, then run the sync again."
                )
                continue
            seen[section].add(plan.lineage_id)
        wanted_fields = {KEY_FIELDS[kind] for kind, name in section_of.items() if name == section}
        for lineage_id, lineage_rows in sorted(lineages.items()):
            front = front_matter_of(working_version(lineage_rows))
            if lineage_id in seen[section] or not any(field in front for field in wanted_fields):
                continue
            working = working_version(lineage_rows)
            if front.get(RETIRED_KEY) is True or working.get("stage") in (RETIRED_STAGE, SPIKED_STAGE):
                continue  # retired by an undo and still down, or declined by a person
            warnings.append(f"{section}/{working.get('slug')}: no longer generated; left as it is")
    return SyncPlan(tuple(pages), tuple(warnings))


WRITER = "knowledge-wiki-sync"


class WikiSyncIncomplete(Exception):
    """Some pages of the plan could not be written. Every other page was written; ``written`` counts them and ``failures`` says, per page, what went wrong."""

    def __init__(self, written: dict[str, int], failures: list[dict[str, str]]) -> None:
        super().__init__(f"{len(failures)} wiki page(s) could not be written: " + "; ".join(f"{failure['page']}: {failure['error']}" for failure in failures))
        self.written = written
        self.failures = failures


def _failure_reason(client: Any, page: PagePlan, error: Exception) -> str:
    """Why one page failed, plainly. A create that finds its id taken by a row this tenant cannot read (an orphan with no tenant, or another tenant's row: the list
    of Items never shows it) fails with a bare conditional-write error; name the id instead."""
    text = f"{type(error).__name__}: {error}"
    if page.action == CREATE and "conditional" in text.lower():
        item_id = page.item_id or page.lineage_id
        try:
            visible = client.get_record("Item", item_id) is not None
        except Exception:  # noqa: BLE001 - the reason is a courtesy; the original error is kept below
            visible = False
        holder = "a row of this publication" if visible else "a row this tenant cannot read (an orphaned row with no tenant, or another tenant's)"
        return f"the id {item_id} is already held by {holder}, so the page cannot be created; remove or move that row, then run the sync again ({text})"
    return text


def apply_plan(client: Any, plan: SyncPlan, *, actor: str, now: str | None = None, run_id: str | None = None) -> dict[str, int]:
    """Write the plan. Creates and updates save drafts; a revision is a new draft version beside the live page.
    Nothing is published. With a ``run_id`` every Item written records the run (``machine_writes.py``), so the run can be undone.

    One page that cannot be written never abandons the pages after it: the rest are written, and the pages that failed are raised together as
    :class:`WikiSyncIncomplete` at the end (a second run writes only what is still missing)."""
    written: dict[str, int] = defaultdict(int)
    failures: list[dict[str, str]] = []
    stamp = machine_write(run_id, WRITER)
    for page in plan.pages:
        if page.action == UNCHANGED:
            continue
        spec = page.spec
        try:
            if page.action == REVISE:
                save_story_version(
                    client, page.lineage_id, front_matter_yaml=page.front_matter_yaml, body_markus=spec.body, actor=actor,
                    change_reason=f"wiki-sync: {spec.kind} text changed", now=now, machine_write=stamp,
                )
            else:
                existing = client.get_record("Item", page.item_id) if page.item_id else None
                save_item(
                    client,
                    ItemFields(
                        type=WIKI_PAGE_ITEM_TYPE, slug=(existing or {}).get("slug") or spec.slug, section=page.section,
                        front_matter_yaml=page.front_matter_yaml, body_markus=spec.body,
                        aliases=list((existing or {}).get("aliases") or []), id=page.item_id or page.lineage_id, machine_write=stamp,
                    ),
                    actor=actor, now=now,
                )
        except Exception as error:  # noqa: BLE001 - reported with the page; the pages after it are still written
            failures.append({"page": f"{page.section}/{spec.slug}", "action": page.action, "error": _failure_reason(client, page, error)})
            continue
        written[page.action] += 1
    if failures:
        raise WikiSyncIncomplete(dict(written), failures)
    return dict(written)


def live_sources(client: Any, lineage_ids: Iterable[str]) -> dict[str, str]:
    """Lineage -> id of the Item row its live page was made from, for the lineages that are live."""
    sources: dict[str, str] = {}
    for lineage_id in lineage_ids:
        row = client.get_record("PublishedItem", published_item_id_for(lineage_id))
        if row is not None and row.get("sourceItemId"):
            sources[lineage_id] = row["sourceItemId"]
    return sources

