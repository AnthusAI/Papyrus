"""Papyrus tools for Tactus procedure agents, shipped inside the package.

A procedure loads them by module name, so it runs the same from an installed site as from a Papyrus checkout:

    Toolset "papyrus" { type = "plugin", modules = {"papyrus_newsroom.tactus_tools"} }

Every public function defined here is a tool. Story writes go through the same functions as the
``papyrus stories`` commands, so an agent can do nothing the CLI could not.
"""

from __future__ import annotations

import io
import json
import time
from typing import Any

from papyrus_newsroom.off_the_loop import off_the_loop as _off_the_loop
from papyrus_newsroom.tactus_runtime import execute_tactus_harnessed as _execute_tactus_harnessed


#: Every tool that writes a Story, or reads one through the gate, and the operation of the agent operation table (papyrus_content.images.operations) it asks the gate for before it
#: touches a record (PPY-0b0f90). A run an agent's wake started is stopped above its rung; a person's own run is never limited. A test fails for a tool in this module that is in
#: neither this table nor TOOLS_THAT_DO_NOT_WRITE_STORIES, and for an operation here that the table does not hold.
STORY_WRITE_OPERATIONS = {
    "papyrus_create_story": "stories_create",
    "papyrus_save_story_version": "stories_save_version",
    "papyrus_copy_edit_story_version": "stories_save_version",
    "papyrus_set_story_slug": "stories_set_slug",
    "papyrus_find_or_register_source": "stories_register_source",
    "papyrus_link_story_reference": "stories_link_reference",
    "papyrus_link_stories": "stories_link_related",
    "papyrus_link_concepts": "stories_link_concepts",
    "papyrus_record_editor_review": "stories_record_review",
    "papyrus_check_story_version": "stories_check_version",
    "papyrus_complete_story_step": "stories_complete_step",
    "papyrus_open_story_assignment": "stories_open_assignment",
    "papyrus_record_story_research": "stories_record_research",
    "papyrus_save_story_outline": "stories_save_version",
    "papyrus_record_story_citation_check": "stories_record_citation_check",
    "papyrus_localize_story": "translations_save",
    "papyrus_curate_reference": "references_curate",
    "papyrus_suggest_story_rating": "ratings_suggest",
    "papyrus_story_picture_guidance": "image_profile_resolve",
    "papyrus_find_story_pictures": "image_search",
    "papyrus_generate_story_picture": "image_generate",
    "papyrus_choose_story_picture": "image_apply",
}
#: The stage move a tool makes when it is given a stage: asked in addition to its own operation.
STORY_STAGE_OPERATION = "stories_set_stage"
#: The tools that write no Story, and why: the rating, announce and assemble runs ask the gate themselves for their own operations; the rest only read, or write another record.
TOOLS_THAT_DO_NOT_WRITE_STORIES = {
    "execute_tactus": "runs a procedure; the procedure's own tools ask the gate",
    "papyrus_editorial_context": "reads the editorial guidance",
    "papyrus_fetch_pdf_text": "reads a PDF",
    "papyrus_rate_items": "the rating agent asks the gate for ratings_suggest itself",
    "papyrus_assign_section": "the section agent asks the gate for references_section_assign itself, and writes a Reference's Section, not a Story",
    "papyrus_review_deadline": "writes a review request's deadline, not a Story",
    "papyrus_deliver_due": "writes a Delivery's due time, not a Story",
    "papyrus_operations_hygiene": "reads, writes flags and re-sends wakes, not a Story",
    "papyrus_announce_story": "the announce run asks the gate for its own operations",
    "papyrus_assemble_issue": "the assembler run asks the gate for its own operations",
    "papyrus_suggest_links": "reads",
    "papyrus_related_concepts": "reads",
    "papyrus_search_concepts": "reads",
    "papyrus_story_version": "reads",
    "papyrus_story_versions": "reads",
    "papyrus_check_story_lenses": "reads",
    "papyrus_stories_citing_source": "reads",
    "papyrus_story_citation_worklist": "reads",
    "papyrus_editor_review_inputs": "reads",
    "papyrus_reference": "reads",
    "papyrus_reference_associations": "reads",
    "papyrus_find_story": "reads",
}


def _plain_lua_data(value: Any) -> Any:
    """A Lua array reaches a tool as a dict keyed 1..n (Tactus 0.56 turns an agent's lists into Lua tables, and its tool
    call turns every table into a dict). Turn those back into lists, all the way down."""
    if isinstance(value, dict):
        if value and all(isinstance(key, int) and not isinstance(key, bool) for key in value) and sorted(value) == list(range(1, len(value) + 1)):
            return [_plain_lua_data(value[key]) for key in sorted(value)]
        return {key: _plain_lua_data(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain_lua_data(item) for item in value]
    return value


def _ask_the_gate(tool: str, stage: str = "") -> None:
    """Stop the calling tool before it writes when the run's rung does not allow its operation. See papyrus_content.agent_gate.story_write_gate."""
    from papyrus_content.agent_gate.story_write_gate import StoryWriteRefused, ask_before_writing

    ask_before_writing(STORY_WRITE_OPERATIONS[tool])
    if stage:
        if stage == "published":
            raise StoryWriteRefused("A Story is published by a person or at a rung that publishes, never by a tool's stage: nothing was written.")
        ask_before_writing(STORY_STAGE_OPERATION)


def execute_tactus(
    tactus: str,
    harness: str = "raw",
    assignment_id: str = "",
    assignment_item_json: str = "",
    corpus_key: str = "",
    max_evidence_items: int = 20,
    research_mode: str = "",
    knowledge_query_scope: dict | None = None,
) -> dict:
    """Execute a Papyrus Tactus snippet through the newsroom runtime.

    Use harness="research" when the caller should provide only the research body.
    The research harness preloads the assignment item, OpenAI web search helper,
    corpus key, and dry-run research-plan finisher.
    """

    return _execute_tactus_harnessed(
        tactus,
        harness=harness,
        assignment_id=assignment_id,
        assignment_item_json=assignment_item_json,
        corpus_key=corpus_key,
        max_evidence_items=max_evidence_items,
        research_mode=research_mode,
        knowledge_query_scope=knowledge_query_scope,
    )


def papyrus_editorial_context(section: str = "", story: str = "") -> dict:
    """Return the publication's current editorial guidance for a section or story: mission, policy,
    section guidance and kill criteria, each with its source. Read it before writing; it overrides memory."""

    from papyrus_newsroom.newsroom import papyrus_editorial_context as _editorial_context

    return _editorial_context(section_id=section, story_lineage_id=story)


def papyrus_fetch_pdf_text(url: str, first_page: int = 1, last_page: int = 0) -> dict:
    """Download a PDF (for example a TTAB or court opinion) and return its text page by page,
    numbered as printed in the file, so findings can be pin-cited. last_page 0 means the end."""

    from papyrus_content.pdf_text import download_pdf, extract_pages

    page_count, pages = extract_pages(download_pdf(url), first_page, last_page)
    return {"url": url, "pageCount": page_count, "pages": pages}


def papyrus_curate_reference(reference_id: str, force: bool = False) -> dict:
    """Curate one Reference before an editor reviews it: capture its full text, store the completeness signals,
    write a summary and, for a research paper, GROBID fields. Safe to run twice (a finished Reference is left alone).
    Returns the outcome and the status of each stage."""

    _ask_the_gate("papyrus_curate_reference")

    from papyrus_content.reference_curation import curate_reference_by_id

    return curate_reference_by_id(reference_id, force=force)


def papyrus_rate_items(story: str = "", change: str = "", what: str = "", stage: str = "", subject_kind: str = "", subject_id: str = "") -> dict:
    """One wake's rating work. On the daily schedule (no change): the published Stories nobody has rated. When a Story is published (change stage_entered,
    stage published): that Story. When a Reference is accepted (change accepted, subject Reference): the Stories based on it. For each Story still unrated, decide
    three stars, four stars or a five-star candidate and, only at a rung the site's policy allows, write it as a suggestion beside the rating and add it to the
    day's one review. Never writes a rating. Returns the counts, each proposal with its reason, the Stories skipped and why, the five-star candidates for a
    person, and the gate's answers."""

    from papyrus_content.rating_agent import rate_items

    return _off_the_loop(rate_items, wake={"story": story, "change": change, "what": what, "stage": stage, "subjectKind": subject_kind, "subjectId": subject_id})


def papyrus_assign_section(change: str = "", what: str = "", subject_kind: str = "", subject_id: str = "") -> dict:
    """One wake's Section work, for a Reference that was accepted (change accepted, subject Reference). Decide its Section once with the site cyclotron's section
    selector and, only at a rung the site's policy allows and when the confidence is at or above the threshold learned from the site's approved Section proof, set
    it. Never changes a Section a person set or cleared. Returns the Reference, the Section or the reason none was set, the calibration and the gate's answers."""

    from papyrus_content.section_on_accept import assign_section

    return _off_the_loop(assign_section, wake={"change": change, "what": what, "subjectKind": subject_kind, "subjectId": subject_id})


def papyrus_review_deadline(review_request_id: str, due_at: str) -> dict:
    """The engine's run for a soft review's deadline wake: read the review request again and, if it still waits for exactly ``due_at``, record "proceeded without
    review" in one conditional write. An answer, a withdrawal or a moved deadline means it does nothing. Never answers, approves or publishes anything."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.review_requests import deadline_run

    return deadline_run(create_authoring_client()[0], review_request_id, due_at)


def papyrus_deliver_due(delivery_id: str, due_at: str) -> dict:
    """The engine's run for a Delivery's due time (the scheduled send): read the Delivery again and, if it still waits for exactly ``due_at``, raise its lock when the lock
    time has come (soft review: approved by the policy when nobody acted; hard review with no approval: one flag, nothing sent), then send what is due through the
    announce agent's deliver steps, with their guards (mode, account, pause, budget). A moved or cleared time means it does nothing."""

    from papyrus_content.announcements.deliver_due import deliver_due

    return deliver_due(delivery_id, due_at)


def papyrus_operations_hygiene() -> dict:
    """The operations hygiene sweep (PPY-50445c): sends again the wake of each overdue record with its own timer's key, reports dead-letter queues and a failed deploy with one flag each, counts runs
    still unknown, and says one line: clean, or what needs a person. It reads, writes flags and re-sends wakes, and nothing else: it never retries a deploy."""

    from papyrus_content.operations_hygiene import run_sweep

    return run_sweep()


def papyrus_announce_story(story: str = "", version: str = "", change: str = "", what: str = "", stage: str = "") -> dict:
    """The announce agent's run for one wake: a Story's page went live (stage_entered into published) or its rating changed (rated). Re-reads the Story as it is now and
    decides from the records, never from the wake: one Announcement and one email Delivery for the Story at a rung the site's policy allows, once however many wakes
    arrive. At observe it writes nothing. Never sends. Returns the Story, the lists that carry it and what was decided."""

    from papyrus_content.agent_gate.door_client import writing_for
    from papyrus_content.list_cadence.story_wake import announce_story

    with writing_for("announcements_compose", "announcements_deliver"):   # the Announcement and Delivery records it writes go through the site's gated write door
        return announce_story(story, version, change, what, stage)


def papyrus_assemble_issue(story: str = "", version: str = "", change: str = "", what: str = "", stage: str = "") -> dict:
    """The newsletter assembler agent's run for one wake: a Story's page went live (stage_entered into published) or its rating changed (rated). Fills the coming issue of each
    periodic list whose working document is the Delivery from every Story that qualified since the list's last sent issue, as the records are now. At the rung observe it writes
    nothing. Never approves, locks, releases or sends. Returns what was added, left out and taken out for each list."""

    from papyrus_content.agent_gate.door_client import writing_for
    from papyrus_content.list_cadence.assembler import assemble_issue

    with writing_for("announcements_assemble_issue"):   # the issue's Delivery and working document go through the site's gated write door
        return assemble_issue(story, version, change, what, stage)


def papyrus_create_story(title: str, section: str, author_label: str, stage: str = "reporting", summary: str = "", based_on_references: str = "",
                         story_type: str = "", variation: str = "") -> dict:
    """Create a story (a new item lineage) in a section at the idea, assignment or reporting stage.
    story_type is one of the site's Story types (the site's storyTypes in its projection.json, for example release, article or post); empty takes the site's default.
    Pass the Reference ids the story is based on, comma separated, in based_on_references: each is linked to the story. A Reference that already has a Story
    based on it is refused, naming that Story: work on it instead. Only a variation of it (the id of an offered or accepted StoryVariation, in variation) asks
    for another. Returns its lineage id, first version id, stage and type."""

    _ask_the_gate("papyrus_create_story")

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_reporting import create_story, link_reference_to_story
    from papyrus_content.story_types import checked_story_type

    item_type = checked_story_type(story_type.strip()) if story_type and story_type.strip() else None
    client, _ = create_authoring_client()
    references = [value.strip() for value in based_on_references.split(",") if value.strip()]
    if references:
        from papyrus_content.story_reporting import current_reference
        from papyrus_content.story_source_dedupe import ensure_source_unclaimed

        rows = [current_reference(client, reference_id) for reference_id in references]
        ensure_source_unclaimed(client, [str(row.get("lineageId") or row["id"]) for row in rows if row], variation=variation or None)   # before anything is created
    item = create_story(client, title=title, section_key=section or None, stage=stage, summary=summary or None, actor=author_label, item_type=item_type)
    for reference_id in references:
        link_reference_to_story(client, item["lineageId"], reference_id, role="based_on", actor=author_label)
    return {"lineageId": item["lineageId"], "versionId": item["id"], "stage": item.get("stage"), "type": item.get("type")}


def papyrus_save_story_version(story: str, body_markus: str, reason: str, author_label: str, front_matter_yaml: str = "", stage: str = "") -> dict:
    """Save the next draft version of a story: YAML front matter (without --- lines) and a Markus body.
    Empty front matter keeps the latest version's. Never publishes. Returns the new version id, and an
    editorialCheck summary (the new version is checked as it is saved; content already checked is not checked again)."""

    _ask_the_gate("papyrus_save_story_version", stage)

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_reporting import latest_story_version, save_story_version

    client, _ = create_authoring_client()
    if not front_matter_yaml:
        latest = latest_story_version(client, story)
        metadata = latest.get("metadata")
        front_matter_yaml = (json.loads(metadata) if isinstance(metadata, str) and metadata else metadata or {}).get("frontMatterYaml") or ""
    record = save_story_version(
        client, story, front_matter_yaml=front_matter_yaml or None, body_markus=body_markus, actor=author_label, change_reason=reason, stage=stage or None
    )
    result = {"versionId": record["id"], "versionNumber": record["versionNumber"], "status": record.get("status")}
    # Every saved version is checked, like the editor's saves; a failed check never undoes the save.
    from papyrus_content.editorial_commands import check_saved_version_best_effort

    result["editorialCheck"] = check_saved_version_best_effort(record["id"], client.graphql)
    return result


def papyrus_link_story_reference(story: str, reference: str, author_label: str, role: str = "", note: str = "", citation_key: str = "") -> dict:
    """Link a Reference to a story: the one link, whatever the reason. role is an optional label (consulted, cited, based_on, see_also or any short label); a Reference linked again keeps or changes its role, and based_on is never weakened.
    Every linked Reference that is accepted shows on the story's Related findings rail unless the story's own citations list already has it. A published story's page is re-rendered at once with no purge (`rerendered`; a failure is in `rerenderWarnings`, never an error)."""

    _ask_the_gate("papyrus_link_story_reference")

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_reporting import link_reference_to_story
    from papyrus_content.story_rerender import rerender_after_write, tool_result

    client, _ = create_authoring_client()
    result = link_reference_to_story(client, story, reference, role=role or None, actor=author_label, note=note or None, citation_key=citation_key or None)
    changed = [story] if result.get("outcome") in ("created", "updated") else []
    return {**result, **tool_result(rerender_after_write(client, changed))}


def papyrus_link_stories(story: str, see_also_stories: Any, author_label: str, note: str = "") -> dict:
    """Link a story to other stories for its See also block: pass the story (lineage id or slug) and see_also_stories (a list, or comma separated), each a lineage id or slug.
    There is no relation to choose. Every one must be an existing story and none the story itself; a link that exists in either direction is left alone. A Reference is linked with papyrus_link_story_reference.
    Returns one row per target with its title, type, stage, outcome (write or exists) and a warning when it is not published yet.
    After a write that created a link, the published stories whose page changed are re-rendered at once with no purge: `rerendered` lists them (lineageId, status ok or failed, purged false);
    a failure is a warning in `rerenderWarnings`, never an error. The change shows on the site within about five minutes."""

    _ask_the_gate("papyrus_link_stories")
    see_also_stories = _plain_lua_data(see_also_stories)

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_links import link_story_set, resolve_link_targets

    targets = see_also_stories.split(",") if isinstance(see_also_stories, str) else list(see_also_stories or [])
    if not targets:
        raise ValueError("At least one related story is required.")
    client, _ = create_authoring_client()
    resolved, others = resolve_link_targets(client, story, targets)
    from papyrus_content.story_rerender import rerender_after_write, tool_result

    lineage = resolved.get("lineageId") or resolved["id"]
    links = link_story_set(client, resolved, others, actor=author_label, provenance="derived", note=note or None)
    wrote = [row for row in links if row["outcome"] == "write"]
    changed = [lineage, *(row["lineageId"] for row in wrote)] if wrote else []
    return {"story": lineage, "links": links, **tool_result(rerender_after_write(client, changed))}


def papyrus_link_concepts(target_kind: str, target: str, concepts: Any, author_label: str, note: str = "") -> dict:
    """Tag a story or a Reference with existing accepted concepts. target_kind is "story" or "reference"; target is the story (lineage id or slug) or the Reference id; concepts is a list
    (or comma separated) of exact node keys, hashtags, names or aliases. A concept is never created and never guessed: an unknown name is an error that lists the closest accepted
    concepts, an ambiguous one lists its node keys. A tag that already exists (also the older related_to, or a mention) is left alone, and a tag a person rejected stays rejected.
    There is no field for a relation or a state. Returns one row per concept with its outcome and whether it has a public wiki page (a warning says when it does not).
    A story whose tag was newly written is re-rendered at once with no purge (`rerendered`; a failure is in `rerenderWarnings`, never an error); a Reference has no public page, so nothing is re-rendered."""

    _ask_the_gate("papyrus_link_concepts")
    concepts = _plain_lua_data(concepts)

    from papyrus_content.concept_tags import tag_with_concepts
    from papyrus_content.graphql_authoring import create_authoring_client

    names = concepts.split(",") if isinstance(concepts, str) else list(concepts or [])
    client, _ = create_authoring_client()
    result = tag_with_concepts(client, target_kind, target, names, actor=author_label, provenance="derived", note=note or None)
    if target_kind != "story":
        return result
    from papyrus_content.story_rerender import rerender_after_write, tool_result

    wrote = any(row["outcome"] == "write" for row in result["concepts"])
    return {**result, **tool_result(rerender_after_write(client, [result["target"]] if wrote else []))}


def papyrus_suggest_links(story: str, kinds: Any = None, limit: int = 5) -> dict:
    """Read only. Ranked related articles, posts and accepted References for a story, computed from its concepts and the concepts related to them (no model call). kinds is a list (or comma
    separated) of articles, posts, references. Each candidate has a score, the shared concepts, the path ('direct' or 'via A, then B') and the exact link command. Already linked content is
    left out. Judge the short list, then link the good ones with papyrus_link_story and papyrus_link_story_reference."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.link_suggestions import suggest_links

    names = kinds.split(",") if isinstance(kinds, str) else list(kinds or [])
    client, _ = create_authoring_client()
    return suggest_links(client, story, kinds=tuple(name.strip() for name in names if name.strip()) or ("articles", "posts", "references"), limit=int(limit or 5))


def papyrus_related_concepts(concept: str, limit: int = 15) -> dict:
    """Read only. The concepts near a concept (an exact node key, hashtag, name or alias of an accepted concept): editor-confirmed links with their explanation, aliases, and concepts that
    co-occur on the same stories and References (count, lift, strength)."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.link_suggestions import related_concepts

    client, _ = create_authoring_client()
    return related_concepts(client, concept, limit=int(limit or 15))


def papyrus_search_concepts(query: str = "", list_all: bool = False, limit: int = 10) -> dict:
    """Read only. Finds accepted concepts by meaning for free text (one embedding, concept vectors only); an exact or prefix name match comes first. The order is relevance, never popularity.
    Each result has the node key, reason, similarity, whether it has a public wiki page, counts of stories and References that carry it (information only) and a duplicate flag. Set list_all
    to list every accepted concept alphabetically. It says so, with the rebuild command, when the concept index is empty or stale."""

    from papyrus_content.concept_search import default_provider, search_concepts
    from papyrus_content.graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    return search_concepts(client, None if list_all else default_provider(), query or None, limit=int(limit or 10), list_all=bool(list_all))


def papyrus_find_or_register_source(url: str, title: str, corpus: str, author_label: str, media_type: str = "text/html", rationale: str = "") -> dict:
    """Return the publication's Reference for a source URL (an opinion PDF, a notice, an article),
    registering it as pending in the corpus when it is new. Use its id with papyrus_link_story_reference."""

    _ask_the_gate("papyrus_find_or_register_source")

    import os

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.reference_intake import canonical_source_url, find_or_create_source_reference

    client, _ = create_authoring_client()
    if not client.get_record("KnowledgeCorpus", corpus):
        raise ValueError(f"Unknown KnowledgeCorpus {corpus}.")
    item = {"source_uri": canonical_source_url(url), "title": title, "media_type": media_type, "ingestion_rationale": rationale or f"Source for a story, registered by {author_label}."}
    publication = os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT", "").rstrip("/")
    return find_or_create_source_reference(client, client.list_records("Reference"), publication=publication, corpus_id=corpus, item=item, actor=f"agent:{author_label}")


def papyrus_set_story_slug(story: str, slug: str, author_label: str) -> dict:
    """Give a story's draft its page address (for example in-re-wemby-corporation for the caption
    In re Wemby Corporation): lowercase letters, digits and single hyphens. New stories start with a
    placeholder slug. Refuses a published story on a site that addresses its Stories by slug: an editor changes a live address there. On a site that addresses its
    Stories by id (urls.storyAddress "id") the slug is only decoration after the id, so a published story's slug changes, the story is republished and no redirect is written."""

    _ask_the_gate("papyrus_set_story_slug")

    import contextlib

    from papyrus_content.story_commands import stories_set_slug

    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        stories_set_slug(["--story", story, "--slug", slug, "--author-label", author_label])
    lines = [line.split("\t") for line in output.getvalue().splitlines() if line.strip()]
    return {"slug": slug, "lines": ["\t".join(line) for line in lines]}


def papyrus_story_version(version: str) -> dict:
    """Read one story version in full: its YAML front matter and Markus body, with its state and stage.
    Use the version ids from papyrus_story_versions or papyrus_save_story_version."""

    from papyrus_content.graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    record = client.get_record("Item", version)
    if record is None:
        raise ValueError(f"Story version not found: {version}")
    metadata = record.get("metadata")
    metadata = json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})
    fields = ("id", "lineageId", "versionNumber", "versionState", "status", "stage", "section", "slug")
    return {**{field: record.get(field) for field in fields}, "frontMatterYaml": metadata.get("frontMatterYaml") or "", "bodyMarkus": record.get("bodyMarkus") or ""}


def papyrus_story_versions(story: str) -> list[dict[str, Any]]:
    """List a story's versions, newest first, with their state, author and reason."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_reporting import story_versions

    client, _ = create_authoring_client()
    fields = ("id", "versionNumber", "versionState", "status", "stage", "versionCreatedAt", "versionCreatedBy", "changeReason")
    return [{field: version.get(field) for field in fields} for version in story_versions(client, story)]


CHECK_WAIT_SECONDS = 10
CHECK_POLL_SECONDS = 1


def _finding(finding: dict[str, Any]) -> dict[str, Any]:
    """One finding for a bot. A finding with no quote is about the whole document (a review rule such as
    general-meaning-first), so it says `scope: "document"`; a paragraph is returned only when the stored finding names one."""
    quote = finding.get("excerpt")
    result = {
        "id": finding.get("id"),
        "rule": finding.get("policyId"),
        "severity": finding.get("severity"),
        "status": finding.get("status"),
        "message": finding.get("message"),
        "quote": quote,
        "scope": "quote" if isinstance(quote, str) and quote.strip() else "document",
        "probability": finding.get("probability"),
    }
    if finding.get("paragraph") not in (None, ""):
        result["paragraph"] = finding["paragraph"]
    return result


def _lanes_finished(lanes: Any) -> bool:
    from papyrus_content.editorial_checks import FINISHED_LANE_STATUSES, _awsjson_document

    return all((lane or {}).get("status") in FINISHED_LANE_STATUSES for lane in (_awsjson_document(lanes) or {}).values() if isinstance(lane, dict))


def _check_result(item: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    findings = [_finding(finding) for finding in run["findings"]]
    from papyrus_content.editorial_checks import lanes_not_run

    violations, reviews = int(run.get("violations") or 0), int(run.get("reviews") or 0)
    lanes = run.get("lanes")
    not_run = lanes_not_run(lanes)
    # A lane that broke (unavailable, failed, partial) makes the result not clean; one switched off or skipped for want of a
    # mission is the publication's choice, so it stays clean but is named in lanesNotRun.
    return {
        "status": "checked",
        "clean": violations == 0 and reviews == 0 and _lanes_finished(lanes),
        "lanesNotRun": not_run,
        "versionId": item["id"],
        "lineageId": run.get("lineageId") or item.get("lineageId"),
        "versionNumber": int(run.get("versionNumber") or item.get("versionNumber") or 0),
        "packVersion": run.get("packVersion"),
        "contentHash": run.get("contentHash"),
        "checkedAt": run.get("checkedAt"),
        "violations": violations,
        "reviews": reviews,
        "findings": findings,
        "lanes": run.get("lanes"),
    }


def papyrus_copy_edit_story_version(story: str, version: str = "", suggest: bool = True) -> dict:
    """Copy-edit one saved version of a story (the newest by default). Applies ONLY the mechanical fixes the site's policies
    declare (a phrase policy with a replacement, such as a stale name, or the uncontracted-forms check where the house voice wants
    contractions) and saves them as one new version by AI; never rewrites anything else, never publishes, never moves the stage.
    Each remaining violation or review finding that quotes text gets rewrite options, stored with the version's check result.
    Returns version (the version id to hand back: the new one, or the one you gave when nothing was mechanical), versionNumber,
    changed, mechanicalFixes, violations, reviews, findings (with suggest options), hold and reason. Return
    {"version": version, "hold": hold, "reason": reason} from the procedure: a hold means an error-severity violation survived and a
    person has to decide, so the engine raises a review request instead of advancing the story."""

    _ask_the_gate("papyrus_copy_edit_story_version")

    from papyrus_content.copy_edit import copy_edit_version
    from papyrus_content.editorial_checks import GraphQLEditorialStore, Services
    from papyrus_content.graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    services = Services(store=GraphQLEditorialStore(execute=client.graphql, tenant_id=getattr(client, "tenant_id", None)))
    return _off_the_loop(copy_edit_version, client, services, story=story, version=version or None, suggest=suggest)


def papyrus_check_story_version(story: str = "", version: str = "", version_number: int = 0, wait_seconds: int = CHECK_WAIT_SECONDS) -> dict:
    """Run the editorial checks (the publication's and the section's policies, rules and classifier lanes) on
    one saved version of a story and return the findings. Name the version by its id (from papyrus_save_story_version
    or papyrus_story_versions), or give the story's lineage id with a version_number (0 = the newest version).
    The version is checked against its own section's policy pack and the result is stored with it.
    Returns status "checked", "skipped" (editorial checks are turned off) or "pending" (no stored result within
    wait_seconds); clean is true only when checked with no violations and nothing for review. Each finding has
    id, rule (policy id), severity, status ("violation" or "review"), message, quote, scope and probability.
    scope is "quote" when the finding quotes the text, and "document" when quote is empty: the finding is about the whole
    document, so judge it against the full text instead of searching for the quote."""

    _ask_the_gate("papyrus_check_story_version")

    from papyrus_content.editorial_commands import read_item_check_run, request_item_check
    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_reporting import story_versions

    client, _ = create_authoring_client()
    if version:
        item = client.get_record("Item", version)
        if item is None:
            raise ValueError(f"Story version not found: {version}")
        if story and item.get("lineageId") != story:
            raise ValueError(f"Version {version} is not a version of story {story}.")
    elif story:
        versions = story_versions(client, story)
        if version_number:
            versions = [row for row in versions if int(row.get("versionNumber") or 0) == version_number]
        if not versions:
            raise ValueError(f"Story {story} has no version {version_number}." if version_number else f"Story not found: {story}")
        item = versions[0]
    else:
        raise ValueError("Give a version id, or a story lineage id (with an optional version_number).")

    summary = request_item_check(item["id"], client.graphql)
    base = {"versionId": item["id"], "lineageId": item.get("lineageId"), "versionNumber": int(item.get("versionNumber") or 0)}
    if summary.get("skipped") and summary["skipped"] != "unchanged":  # "unchanged": already checked, the stored result stands
        return {**base, "status": "skipped", "clean": False, "reason": summary["skipped"], "findings": []}
    deadline = time.monotonic() + max(wait_seconds, 0)
    while True:
        run = read_item_check_run(item["id"], client.graphql)
        if run is not None:
            return _check_result(item, run)
        if time.monotonic() >= deadline:
            return {**base, "status": "pending", "clean": False, "findings": []}
        time.sleep(CHECK_POLL_SECONDS)


def papyrus_editor_review_inputs(story: str, version: str) -> dict:
    """Everything an editor reads to review one story version: the version (front matter and Markus body), its pipe tables
    (the editorial check skips them), the References linked to the story, the brief (or none: then the doctrine is the brief),
    the editorial context with its hash, and the editorial check run on that exact version (Humanus rules and the Jev lane)."""

    from papyrus_content.editor_review import gather_review_inputs
    from papyrus_content.graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    return gather_review_inputs(
        client, story, version,
        run_check=lambda version_id: papyrus_check_story_version(version=version_id),
        read_context=lambda lineage: papyrus_editorial_context(story=lineage),
    )


def papyrus_record_editor_review(story: str, version: str, review: dict, model: str, context_hash: str) -> dict:
    """Record the editor's review as Item.metadata.editorReview on the version it reviewed and return the stage-bot contract
    {version, hold, reason, verdict}: approve lets the engine advance the story, revise or reframe holds it. A review that
    left a criterion unassessed or has an error-level failure cannot approve. Writes metadata only: never a Message, never a
    state or stage change, never publishing."""

    _ask_the_gate("papyrus_record_editor_review")
    review = _plain_lua_data(review)

    from datetime import datetime, timezone

    from papyrus_content.editor_review import record_review
    from papyrus_content.editorial_commands import read_item_check_run
    from papyrus_content.graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    stored = read_item_check_run(version, client.graphql)
    check = _check_result({"id": version, "lineageId": story}, stored) if stored is not None else None
    return record_review(client, story, version, review, model=model, context_hash=context_hash, check=check,
                         at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))


def papyrus_check_story_lenses(story: str, lens: str = "") -> dict:
    """Read only. Run the checks of the four review lenses (people, agents, search, social) that code can run on the Story's current version, without the
    network. Returns each finding with its lens step, state and message, the counts, and the problems that must be fixed before a lens step can close as done.
    Leave lens empty for all four."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.lens_evidence import blockers, run_checks, site_for_checks, story_from_row, summarize
    from papyrus_content.story_reporting import current_story_version

    client, _ = create_authoring_client()
    row = story_from_row(current_story_version(client, story))
    findings = run_checks(row, site_for_checks(), lens=lens or None, fetch_image=None)
    return {"story": story, "versionId": row.version_id, "findings": findings, "counts": summarize(findings), "problems": [f"{f['step']}: {f['check']}: {f['message']}" for f in blockers(findings)]}


def papyrus_complete_story_step(story: str, step: str, note: str, author_label: str) -> dict:
    """Mark one step of the Story's checklist done, as this agent, with the findings note the step needs (what you checked and found, what you linked and left
    out). The checklist's own rules apply: the review of readers (review_people) is closed only by a person, a step the records prove (fact check, illustration,
    rating) is closed by its records and never by hand, and an agent never skips, marks not applicable or reopens a step. A refused change is raised."""

    _ask_the_gate("papyrus_complete_story_step")

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_checklist import ACTOR_AGENT, set_step

    client, _ = create_authoring_client()
    row = set_step(client, story, step, "done", actor={"kind": ACTOR_AGENT, "label": author_label}, note=note)
    return {"story": story, "step": step, "state": row["state"]}
def papyrus_stories_citing_source(reference: str) -> list[dict]:
    """Read only. The Stories already linked to a Reference (its id or lineage id), each with the role it links it by (consulted, cited, based_on). Use it before
    making a Story from a source: a decision that already has a Story is updated, not made again. An empty list means no Story is linked to it."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_real_steps import stories_citing_source

    client, _ = create_authoring_client()
    return stories_citing_source(client, reference)


def papyrus_open_story_assignment(story: str, direction: str, author_label: str, title: str = "", corpus_key: str = "") -> dict:
    """Open the research Assignment of a Story the run is making from a finding: its instructions are the direction (what the Story is to find out), and it works
    on this Story. This is what the Story's direction step reads. corpus_key names the corpus when the site has more than one (empty: the site's own). Returns the assignment id."""

    _ask_the_gate("papyrus_open_story_assignment")

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_real_steps import open_assignment

    client, _ = create_authoring_client()
    return open_assignment(client, story, direction=direction, actor=author_label, title=title, corpus_key=corpus_key)


def papyrus_record_story_research(assignment: str, summary: str, sources: Any, author_label: str) -> dict:
    """Record what the run found as the Assignment's research packet: a summary of the findings and the sources it read, a list of {url, title}. This is what the
    Story's research step reads. Record it after reading the sources and before writing the outline."""

    _ask_the_gate("papyrus_record_story_research")

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_real_steps import record_research

    client, _ = create_authoring_client()
    return record_research(client, assignment, summary=summary, sources=list(sources or []), actor=author_label)


def papyrus_save_story_outline(story: str, body_markus: str, reason: str, author_label: str) -> dict:
    """Save an outline of the Story as a version and mark that version as the Story's outline (its outline step). Save the draft afterwards with
    papyrus_save_story_version: a version after the outline is the draft. Never publishes, never changes the stage."""

    _ask_the_gate("papyrus_save_story_outline")

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_real_steps import save_outline

    client, _ = create_authoring_client()
    return save_outline(client, story, body_markus=body_markus, reason=reason, actor=author_label)
def papyrus_story_citation_worklist(story: str, version: str = "") -> dict:
    """The citation check's worklist for a Story version (the current one when ``version`` is empty): each source the version cites and each cited passage, with
    every answer empty, and the digest that ties answers to this exact text. Fill it in, then record it with papyrus_record_story_citation_check."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_citation_check import story_version_facts, worklist
    from papyrus_content.story_reporting import current_story_version

    client, _ = create_authoring_client()
    row = client.get_record("Item", version) if version else current_story_version(client, story)
    if row is None or (row.get("lineageId") or row["id"]) != story:
        raise ValueError(f"Version {version} is not a version of story {story}.")
    _, entries, body, number = story_version_facts(row)
    return worklist(lineage=story, version_id=row["id"], version_number=number, body=body, entries=entries)


def papyrus_record_story_citation_check(story: str, answers: dict, author_label: str, version: str = "") -> dict:
    """Check a filled-in citation worklist against the Story version (the current one when ``version`` is empty) and against each source as read. Only an answer
    set with no finding is recorded: it is stored on the version and closes the Story's fact-check step in the checklist, by this agent. Every finding is
    returned otherwise and nothing is recorded. Writes the version's metadata and the step only: never a stage change, never publishing."""

    _ask_the_gate("papyrus_record_story_citation_check")

    from datetime import datetime, timezone

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_checklist import ACTOR_AGENT
    from papyrus_content.story_citation_check import check_and_record
    from papyrus_content.story_reporting import current_story_version

    client, _ = create_authoring_client()
    row = client.get_record("Item", version) if version else current_story_version(client, story)
    if row is None or (row.get("lineageId") or row["id"]) != story:
        raise ValueError(f"Version {version} is not a version of story {story}.")
    outcome, step = check_and_record(client, story, row, answers, actor={"kind": ACTOR_AGENT, "label": author_label},
                                     checked_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
    return {"version": row["id"], "passed": outcome.passed, "step": step, "findings": outcome.findings}


def papyrus_localize_story(story: str, language: str, ceiling_usd: float = 0.0, source_version: int = 0, automation_id: str = "", procedure_key: str = "") -> dict:
    """Translate the published version of a Story into one language (papyrus.story.localize): draft the changed blocks, then the translator agent revises
    them against the checks' findings (the parity rules, the bilingual judge and the language's copy-edit policies; tools check, check_document, revise, dismiss and
    done) until it declares the translation done, and save the result as an unpublished version of the Story's localization (lineage <story>--<language>),
    author AI. Never publishes. Returns {story, language, version, reason, outcome, published, rounds, costUsd, sourceCharacters, findings, runKey}; outcome is
    saved (reason is the agent's summary), waiting (the budget or the run's time window was reached: nothing saved, every turn stored; a time window puts the request back to wanted so the dispatcher starts the next wake), unchanged or stopped; no
    translation is held or failed and no review request is raised. ceiling_usd > 0 is this run's budget;
    source_version names the source version the run was started for (0: the published one). automation_id (the automation that started the run) or procedure_key (the registered procedure) names where the earlier runs' cost is read for the prediction. A run with no translation request, or one
    for an older source than the request names, stops before any model call."""

    _ask_the_gate("papyrus_localize_story")

    import os

    from papyrus_content.agent_gate.run_context import deadline_from_environment
    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.localize.run import localize_story

    client, _ = create_authoring_client()
    return localize_story(client, story=story, language=language, ceiling_usd=ceiling_usd or None, source_version=source_version or None,
                          automation_id=automation_id or None, procedure_key=procedure_key or None, deadline=deadline_from_environment(os.environ))


REFERENCE_TEXT_CHARACTERS = 6000


def papyrus_reference(reference_id: str, max_characters: int = REFERENCE_TEXT_CHARACTERS) -> dict:
    """Read one Reference: its title, address, source, published date, corpus, curation status and stars, the curation summary, and the first max_characters of its
    captured text (textTruncated says when there is more). Read only. A Reference whose text was never captured has an empty text."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.priming_export import reference_content
    from papyrus_content.story_reporting import current_reference

    client, _ = create_authoring_client()
    row = current_reference(client, reference_id)
    if row is None:
        raise ValueError(f"Reference not found: {reference_id}")
    try:
        content = reference_content(client, row, None)
    except Exception:  # noqa: BLE001 - a Reference whose stored text cannot be read is read without it, and says so
        content = {"summary": "", "body": ""}
    limit = max(0, int(max_characters or REFERENCE_TEXT_CHARACTERS))
    body = str(content.get("body") or "")
    fields = ("id", "lineageId", "title", "sourceUri", "sourceName", "sourcePublishedAt", "corpusId", "curationStatus", "starRating", "section", "createdAt")
    return {**{field: row.get(field) for field in fields}, "summary": str(content.get("summary") or ""), "text": body[:limit], "textTruncated": len(body) > limit}


def papyrus_reference_associations(reference_id: str, limit: int = 8) -> dict:
    """Read only, from the knowledge base: the accepted Concepts a Reference names (makers, models, tasks) and the published Stories and References that share
    them, best first, each with its type. Use it to find the Stories a Reference may already be about. No model call."""

    from papyrus_content.association_suggestions import suggest_associations
    from papyrus_content.graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    found = suggest_associations(client, "reference", reference_id, kinds=("articles", "posts", "references"), limit=int(limit or 8))
    stories = [entry for kind in ("articles", "posts") for entry in found["candidates"].get(kind, [])]
    return {"reference": found["item"], "concepts": [{key: concept.get(key) for key in ("lineageId", "name", "nodeKey", "score", "reason")} for concept in found["concepts"]],
            "stories": sorted(stories, key=lambda entry: -float(entry.get("score") or 0)), "references": found["candidates"].get("references", []), "notes": found["notes"]}


def papyrus_find_story(story: str) -> dict:
    """Read only. Find a Story by its lineage id or its slug, in any stage, published or not. Returns found false when there is none; otherwise its lineage id,
    type, section, stage, status, slug, current version id, that version's YAML front matter, the same front matter as a JSON object in frontMatterJson (decode it
    with tactus.io.json to change fields and save it back as front matter: JSON is YAML), and its Markus body."""

    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_links import resolve_story

    client, _ = create_authoring_client()
    try:
        current = resolve_story(client, story)
    except ValueError:
        return {"found": False, "story": story}
    metadata = current.get("metadata")
    metadata = json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})
    import yaml

    fields = ("lineageId", "type", "section", "stage", "status", "slug")
    front_matter_yaml = metadata.get("frontMatterYaml") or ""
    parsed = yaml.safe_load(front_matter_yaml) if front_matter_yaml.strip() else {}
    return {"found": True, **{field: current.get(field) for field in fields}, "versionId": current.get("id"), "frontMatterYaml": front_matter_yaml,
            "frontMatterJson": json.dumps(parsed if isinstance(parsed, dict) else {}, default=str, ensure_ascii=False), "bodyMarkus": current.get("bodyMarkus") or ""}


def papyrus_suggest_story_rating(story: str, stars: int, author_label: str) -> dict:
    """Suggest stars for a Story nobody has rated: 3 or 4, or 5 for a five-star candidate a person decides. The suggestion sits beside the rating and is never the
    rating; a Story a person rated is refused, because a person's rating always wins. A person confirms it. Returns the Story, the stars and whether it is a candidate."""

    _ask_the_gate("papyrus_suggest_story_rating")

    import os
    from datetime import datetime, timezone

    from papyrus_content import rating_suggestions
    from papyrus_content.agent_gate import run_context
    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_reporting import current_story_version

    run = run_context.from_environment(os.environ)
    client, _ = create_authoring_client()
    current = current_story_version(client, story)
    by = f"agent:{author_label}"
    try:
        row = rating_suggestions.read_suggestion_row(client, current["id"])
        suggestion = rating_suggestions.write_suggestion(client, row, int(stars), by=by, run=run.run_id if run else None,
                                                         now=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"))
    except rating_suggestions.SuggestionError as error:
        raise ValueError(str(error)) from error
    return {"lineageId": current.get("lineageId") or story, "stars": int(stars), "candidate": bool(suggestion.get("candidate")), "suggestedBy": by,
            "run": run.run_id if run else None}


# --- Illustration (PPY-579260): the picture toolchain as tools, over the same operation handlers the image-service door and the CLI run (papyrus_content.images) ---------------------

#: What the choose tool also asks the gate for, besides its own image_apply: it brings a picture in as a candidate (from an address) and records the pick.
_CHOOSE_ALSO_ASKS = ("image_candidate_add", "image_select", "image_profile_resolve")
#: Candidate origins that are the site's own work and carry no outside licence.
_OWN_ORIGINS = ("generated", "figure")


def _picture_target(story: str) -> dict:
    return {"kind": "story", "lineageId": story}


def _run_image_operation(name: str, arguments: dict, author_label: str) -> dict:
    """Run one operation of the image table as this agent, through the one executor every front end uses. The gate was asked by the caller; a refusal of the operation itself is raised."""
    from papyrus_content.images.handlers import Caller, execute

    answer = execute(name, arguments, Caller(kind="agent", subject=author_label, through="tactus"))
    if not answer["ok"]:
        error = answer["error"]
        raise ValueError(f"{name} was refused ({error['code']}): {error['message']} {json.dumps(error.get('details') or {})}")
    return answer["result"]


def papyrus_story_picture_guidance(story: str, use: str = "cover", image_type: str = "") -> dict:
    """Read only. What to follow before making or choosing a Story's picture: the style that applies to this Story and use (the image types its profile allows, the rules
    and the constraints) and, when the site has a design system, its figure guide (what `papyrus figures design show --guide` prints). Read it first; pick an image type from availableTypes."""

    _ask_the_gate("papyrus_story_picture_guidance")

    style = _run_image_operation("image_profile_resolve", {"target": _picture_target(story), "use": use, **({"imageType": image_type} if image_type else {})}, "illustration agent")
    from papyrus_content.figures import records
    from papyrus_content.figures.design_system_cli import describe_stored, read_stored
    from papyrus_content.graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    stored = read_stored(records.open_records(client), None)
    return {"story": story, "style": style, "designSystem": describe_stored(stored, guide=True) if stored is not None else None}


def papyrus_find_story_pictures(story: str, query: str = "", image_type: str = "", use: str = "cover", source: str = "", cursor: str = "") -> dict:
    """Read only. Find stock pictures for a Story, four at a time (empty query: worked out from the Story). Each has its creator and licence; a picture without both cannot be
    chosen. Choose one with papyrus_choose_story_picture, giving its imageUrl as image_url with its creator as credit and its licence name as licence."""

    _ask_the_gate("papyrus_find_story_pictures")

    arguments = {"target": _picture_target(story), "use": use, "query": query, "imageType": image_type, "source": source, "cursor": cursor}
    return _run_image_operation("image_search", {key: value for key, value in arguments.items() if value not in ("", None)}, "illustration agent")


def papyrus_generate_story_picture(story: str, brief: str, author_label: str, image_type: str = "", use: str = "cover") -> dict:
    """Make one picture for a Story from a brief, in the publication's style, when the site's image generation is configured and approved for spending (spend ledger, ceilings and
    the site's models are the service's; a refusal is raised). The brief says what the picture shows, never the style. Returns the round and candidate ids; a generated picture may
    arrive later: choose it with papyrus_choose_story_picture once its status is ready."""

    _ask_the_gate("papyrus_generate_story_picture")

    arguments = {"target": _picture_target(story), "use": use, "brief": brief, **({"imageType": image_type} if image_type else {})}
    return _run_image_operation("image_generate", arguments, author_label)


def papyrus_choose_story_picture(story: str, alt: str, author_label: str, candidate: str = "", image_url: str = "", credit: str = "", licence: str = "", source_url: str = "",
                                 image_type: str = "", use: str = "cover", reason: str = "") -> dict:
    """Put a picture on a Story as its cover (a draft version; this tool never publishes, and no person has reviewed it yet). The site's imageReview setting decides what that means:
    after_the_fact, the cover does not hold the Story back and a person looks later; before_publish, the Story cannot publish until a person has looked at it (the result says which). Give either candidate (a generated or already brought-in
    candidate id) or image_url (a stock picture's address, which is brought in as a candidate first). A picture from outside needs its credit AND its licence: with either missing
    nothing is changed. alt is written by someone who saw the picture: it describes what it shows and never repeats the brief."""

    _ask_the_gate("papyrus_choose_story_picture")

    from papyrus_content.agent_gate.story_write_gate import ask_before_writing
    from papyrus_content.graphql_authoring import create_authoring_client
    from papyrus_content.story_reporting import current_story_version

    if bool(candidate) == bool(image_url):
        raise ValueError("Give exactly one of candidate and image_url.")
    for operation in _CHOOSE_ALSO_ASKS:
        ask_before_writing(operation)

    kind_and_use = {"target": _picture_target(story), "use": use}
    typed = {"imageType": image_type} if image_type else {}
    if image_url:
        problem = _licence_problem(credit, licence)
        if problem:
            raise ValueError(f"{problem} Nothing was changed.")
        added = _run_image_operation("image_candidate_add", {"target": _picture_target(story), "url": image_url, "credit": credit, "licence": licence,
                                                              **({"sourceUrl": source_url} if source_url else {}), **({"imageType": image_type} if image_type else {})}, author_label)
        candidate = added["candidateId"]
    else:
        record = _run_image_operation("image_candidate_get", {"candidateId": candidate}, author_label)["candidate"]
        provenance = record.get("provenance") or {}
        if record.get("origin") not in _OWN_ORIGINS and not provenance.get("ours"):
            problem = _licence_problem(provenance.get("credit") or "", provenance.get("licence") or "")
            if problem:
                raise ValueError(f"{problem} Nothing was changed.")
        typed = typed or ({"imageType": record["imageType"]} if record.get("imageType") else {})

    _run_image_operation("image_select", {"candidateId": candidate, "reason": reason or f"Chosen as the {use} by {author_label}."}, author_label)
    client, _ = create_authoring_client()
    guard = current_story_version(client, story)["id"]
    applied = _run_image_operation("image_apply", {"candidateId": candidate, **kind_and_use, **typed, "alt": alt, "expectedCurrentVersionId": guard}, author_label)
    review = _run_image_operation("image_profile_resolve", {"target": _picture_target(story), "use": use, **typed}, author_label)["imageReview"]
    return {"story": story, "candidate": candidate, "reviewStatus": applied["reviewStatus"], "savedVersion": applied["savedVersion"], "imageType": applied.get("imageType", ""),
            "imageReview": review, "publishBlocked": review == "before_publish",
            "next": ("The site reviews pictures after the fact: the cover does not hold the Story back, and a person looks at it later." if review == "after_the_fact"
                     else "The site reviews pictures before publishing: this agent's cover is a draft, and the Story cannot publish until a person looks at it and applies it again with reviewed.")}


def _licence_problem(credit: str, licence: str) -> str:
    """Why a picture from outside may not be put on a Story: it needs who made it and the licence it may be used under. Empty when it has both."""
    missing = [name for name, value in (("credit", credit), ("licence", licence)) if not (value or "").strip()]
    return f"A picture from outside needs its {' and '.join(missing)} before it is applied; never apply an image without a licence." if missing else ""


def _write_operations(tool: str, arguments: dict[str, Any]) -> tuple[str, ...]:
    """Every operation the tool asked the gate for (``_ask_the_gate`` and the choose tool's extras): the record writes it makes are made under all of them, and the site's gate must allow each."""
    operations = [STORY_WRITE_OPERATIONS[tool]]
    if arguments.get("stage"):
        operations.append(STORY_STAGE_OPERATION)
    if tool == "papyrus_choose_story_picture":
        operations.extend(_CHOOSE_ALSO_ASKS)
    return tuple(dict.fromkeys(operations))


def _conducted(tool: Any, operation: str) -> Any:
    """The tool as a procedure calls it: the gate's answer and what the tool did are kept for the run record (``papyrus_content.agent_gate.story_write_gate``).

    A run at the rung ``observe`` is the dry run: the gate answers ``would_do``, the tool changes nothing, the call is recorded as what the run would have done, and the procedure is
    told so (``wouldDo``) and goes on with its real steps; a procedure that reads a field of a write's answer checks ``wouldDo`` first. A tool the gate allowed that writes adds the
    Story it changed and the version it made to the run's conduct log. A person's own run is neither limited nor recorded."""
    import functools
    import inspect

    from papyrus_content.agent_gate.door_client import writing_for
    from papyrus_content.agent_gate.story_write_gate import StoryWriteWouldDo, record_would_do, record_write
    from papyrus_content.images.operations import operation as operation_row

    writes = operation_row(operation).effect != "read"

    @functools.wraps(tool)
    def conducted(*args: Any, **kwargs: Any) -> Any:
        arguments = dict(inspect.signature(tool).bind(*args, **kwargs).arguments)
        try:
            if writes:   # an agent's run sends each record write to the site's gated write door under these operations (agent_gate/door_client.py)
                with writing_for(*_write_operations(tool.__name__, arguments)):
                    result = tool(*args, **kwargs)
            else:
                result = tool(*args, **kwargs)
        except StoryWriteWouldDo as would:
            record_would_do(would.answer.operation, arguments)
            return {"wouldDo": True, "written": False, "operation": would.answer.operation,
                    "note": f"The agent is at the rung observe: {would.answer.operation} was recorded as what this run would do, and nothing was written."}
        if writes:
            record_write(operation, arguments, result)
        return result

    return conducted


for _name, _operation in STORY_WRITE_OPERATIONS.items():
    globals()[_name] = _conducted(globals()[_name], _operation)
del _name, _operation
