"""The editorial checklist of one Story (docs/story-procedure.md, "The checklist").

The Story procedure (``newsroom_process.STEPS``) is the template. Following Kanbus, each live step of it is a sub-task of the Story: an ``Item`` of type
``sub-task`` whose ``parentLineageId`` is the Story's lineage. The ``Item`` table is the newsroom's one issues table; there is no separate table. A
Story's steps are one index read (``itemsByParent``: parent, then ``sortTitle``, the zero-padded step order). Item versioning is the history: every
change is a new version with its creator and time. A small summary (counts by state) is kept on the Story's current version
(``metadata.checklist``) so a board card needs no extra query.

Fields of a sub-task Item: ``lineageId`` ``step-<story>-<key>``, ``title`` (the step's words), ``status`` (the state: ``open``, ``done``, ``skipped``,
``not_applicable``), ``typeStatus``, ``sortTitle``, ``parentLineageId``, ``versionCreatedBy`` / ``versionCreatedAt`` (the actor and time),
``changeReason`` (the reason or findings note) and ``metadata.checklist`` (step key, template version, the command, and this version's actor kind,
sub, reason, note and evidence reference). A sub-task has no stage, no section and no body: it never reaches a board column, a listing or a page,
and ``sub-task`` is a system type (``content_item_lifecycle.SYSTEM_ITEM_TYPES``), so it is never a Story and never publishable.

* A change records the number of the Story version it was made against (``storyVersion``); ``newsroom_process.resolve`` reads a ``done`` of a versioned
  step (copy edit, review lenses) against an earlier version as stale (docs/story-procedure.md, "Staleness").
* A step is ``open``, ``done``, ``skipped`` or ``not_applicable``. Skipped and not applicable need a reason; a manual step (the four review
  lenses) needs a short findings note to be done. 
* The existing writes (research packet, outline, draft, passed copy-edit check) mark their step done through the evidence logic of
  ``newsroom_process.assess``; ``sync_checklist`` runs once after a write, never on a schedule.
* A template with a new step gives an unpublished Story that step as ``open`` the next time the Story changes.
* Publishing refuses while a required step is open (``require_checklist_closed``, called by ``publishing.publish_item``).
* A translation (``{story}--{language}``) has a checklist of its own with the translation template (``TRANSLATION_STEPS``), and publishing it checks that
  one (docs/story-translation-procedure.md, "The language checklist"). Rating and the cover are the original's and are not rows of the translation.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from contextvars import ContextVar
from typing import Any

from .item_front_matter import metadata_to_change
from .newsroom_process import (
    DONE,
    LIVE,
    NOT_APPLICABLE as EVIDENCE_NOT_APPLICABLE,
    DEFAULT_PROCEDURE,
    Procedure,
    STEP_BY_KEY,
    Step,
    TEMPLATE_VERSION,
    ADDED_AFTER_PUBLISH_KEYS,
    assess,
    procedure_of,
    story_facts,
)
from .record_helpers import to_aws_json

SUB_TASK_TYPE = "sub-task"
INDEX = "itemsByParent"
SUMMARY_KEY = "checklist"
MANUAL_FLAG = "manual"
CLAIMS_KEY = "factCheckClaims"   # the status of each cited passage (story_citation_check.claim_statuses), kept on the version so the console reads it with the Story

OPEN = "open"
STEP_DONE = "done"
SKIPPED = "skipped"
NOT_APPLICABLE = "not_applicable"
STATES = (OPEN, STEP_DONE, SKIPPED, NOT_APPLICABLE)
NEEDS_REASON = (SKIPPED, NOT_APPLICABLE)
CLOSED_STATES = (STEP_DONE, SKIPPED, NOT_APPLICABLE)

ACTOR_PERSON = "person"
ACTOR_AGENT = "agent"
ACTOR_SYSTEM = "system"
ACTOR_KINDS = (ACTOR_PERSON, ACTOR_AGENT, ACTOR_SYSTEM)
TEMPLATE_ACTOR = {"kind": ACTOR_SYSTEM, "label": "Automatically, from the template"}
#: What proves each step, in the words an editor reads after "Automatically, from ".
EVIDENCE_SOURCES = {
    "choose": "the Story's stage", "direction": "the research direction", "research": "the research packet", "outline": "the outline",
    "draft": "the draft version", "fact_check": "the citation check", "copy_edit": "the copy-edit check", "illustration": "the cover", "rated": "the editor's star rating", "related_content": "the Story's links", "publish": "publishing",
}


#: True while a bulk migration of the board brings a checklist up to date: every step version written then is marked, and the Item change feed makes no
#: step change of a marked version, so the migration wakes no agent that listens for a step (``item_change_feed._step_changes``).
BULK_MIGRATION_FLAG = "bulkMigration"
_step_writes_belong_to_a_bulk_migration: ContextVar[bool] = ContextVar("step_writes_belong_to_a_bulk_migration", default=False)


def evidence_actor(key: str) -> dict[str, Any]:
    """The actor of a step the records proved: nobody, so the label says where the proof came from."""
    return {"kind": ACTOR_SYSTEM, "label": f"Automatically, from {EVIDENCE_SOURCES.get(key, 'the records')}"}


#: The step the publish action itself completes; the gate never waits for it.
PUBLISH_KEY = "publish"


class ChecklistError(ValueError):
    """A change to a checklist step that the rules refuse. ``open_steps`` lists the steps that block a publish: ``[{"key", "label"}]`` (PPY-0515e1).
    ``code`` is a typed reason where a caller must tell it apart from the others (see ``code`` where it is set)."""

    def __init__(self, message: str = "", open_steps: list[dict[str, str]] | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.open_steps = list(open_steps or [])
        self.code = code


TRANSLATE_KEY = "translate"
FAITHFULNESS_KEY = "faithfulness"
COPY_EDIT_KEY = "copy_edit"
HUMAN_REVIEW_KEY = "human_review"
#: The steps the translation run's own records prove for the version it saved (``provenance.checklist``); a person cannot tell them apart from the run's work.
TRANSLATION_PROOF_KEYS = (TRANSLATE_KEY, FAITHFULNESS_KEY, COPY_EDIT_KEY)
#: The site step a translation's ``human_review`` follows: it is required where the site's procedure requires its readers' review.
SITE_REVIEW_KEY = "review_people"
TRANSLATION_RUN_ACTOR = {"kind": ACTOR_SYSTEM, "label": "Automatically, from the translation's records"}
#: The review steps whose done answer is the human review stamp of their lineage: an original's (or an imported Story's) review of readers, a translation's
#: review by a person. A person closes them, or an agent in a person's session.
REVIEW_STAMP_KEYS = (SITE_REVIEW_KEY, HUMAN_REVIEW_KEY)

#: The template of a translation's checklist. ``human_review`` is optional here and made required by :func:`translation_procedure` where the site requires it.
TRANSLATION_STEPS: tuple[Step, ...] = (
    Step(TRANSLATE_KEY, "reporting", "Translation run", "Translated", "papyrus stories localizations create <original story> --language <language>", LIVE, False,
         "Proved by the run (or the finished copy a person imported) that saved the version: its provenance names the source version."),
    Step(FAITHFULNESS_KEY, "reporting", "Translation run", "Checked against the original", "papyrus stories localizations create <original story> --language <language>", LIVE, False,
         "Proved by the run's parity rules and bilingual judge. The translator agent fixes or dismisses (with a recorded reason) every finding that blocks before the run ends; finished copy a person imported with an error finding left keeps this step open."),
    Step(COPY_EDIT_KEY, "reporting", "Translation run", "Copy-edited in its language", "papyrus stories localizations create <original story> --language <language>", LIVE, False,
         "Proved by the run's final copy-edit check of every block."),
    Step(HUMAN_REVIEW_KEY, "review", "A person", "Reviewed by a person",
         "papyrus stories steps complete {story} --step human_review --state done --note <findings>", LIVE, True,
         "A person reads the translation and records the findings; this is the translation's human review stamp. An agent in a person's session records it too "
         "(--on-instruction-of and --quote name the person, and are optional). Done against one version: an edit afterwards drops it. Required where the site's procedure requires "
         "its readers' review (the review_people step).", True, versioned=True),
    Step(PUBLISH_KEY, "published", "A person", "Publish the translation", "papyrus stories publish --id <item id>", LIVE, False, "The only hard gate."),
)


def translation_procedure(site: Procedure) -> Procedure:
    """The steps of a translation's checklist for a site: the template, with ``human_review`` required as the site's procedure says (``translationHumanReview``),
    or, where it says nothing, exactly when its readers' review is live and required. A site that sets it false relies on the run's own checks."""
    review = site.by_key.get(SITE_REVIEW_KEY)
    if site.translation_human_review is not None:
        required = site.translation_human_review
    else:
        required = review is not None and review.status == LIVE and not review.optional
    steps = tuple(dataclasses.replace(step, optional=False) if step.key == HUMAN_REVIEW_KEY and required else step for step in TRANSLATION_STEPS)
    return Procedure(steps, "translation", site.version)


def is_translation_version(client, current: dict[str, Any]) -> bool:
    """Whether the lineage of ``current`` (its newest version) is a translation: it names the original it translates and is not an independently authored edition."""
    from .authored_editions import is_authored
    from .item_language import localization_original

    return localization_original(current, getattr(client, "tenant_id", None)) is not None and not is_authored(current)


def procedure_for_version(client, current: dict[str, Any]) -> tuple[Procedure, bool]:
    """The procedure whose steps the lineage of ``current`` has, and whether that lineage is a translation. A translation has the language checklist; every other lineage
    has the site's own procedure."""
    if is_translation_version(client, current):
        return translation_procedure(procedure_of(client)), True
    return procedure_of(client), False


def procedure_for_lineage(client, lineage: str) -> tuple[Procedure, bool]:
    """The procedure whose steps ``lineage``'s checklist has, and whether the lineage is a translation (its newest version names the original it translates)."""
    from .story_reporting import latest_story_version

    try:
        current = latest_story_version(client, lineage)
    except ValueError:   # no such Story: the caller's own error says so
        return procedure_of(client), False
    return procedure_for_version(client, current)


def template_steps(procedure: Procedure = DEFAULT_PROCEDURE) -> list:
    """The steps a Story's checklist has: every live step of the procedure (the site's own, or the default), in order. A step that is off or not built cannot be done, so it has no item."""
    return [step for step in procedure.steps if step.status == LIVE]


def step_order(key: str, procedure: Procedure = DEFAULT_PROCEDURE) -> int:
    return [step.key for step in procedure.steps].index(key)


def required_keys(procedure: Procedure = DEFAULT_PROCEDURE) -> list[str]:
    """The steps that must be closed before a Story publishes: required (not optional) and live, except publishing itself."""
    return [step.key for step in template_steps(procedure) if not step.optional and step.key != PUBLISH_KEY]


def step_id(lineage: str, key: str) -> str:
    return f"step-{lineage}-{key}"


def utc_now() -> str:
    from .publishing import utc_now_iso

    return utc_now_iso()


def read_steps(client, lineage: str) -> list[dict[str, Any]]:
    """The Story's steps, in template order. One index read by parent (the Story's lineage).

    Each step is the newest version of its sub-task Item; its ``history`` is every version's entry, oldest first."""
    versions: dict[str, list[dict[str, Any]]] = {}
    for row in client.list_by_index(INDEX, lineage):
        if row.get("type") == SUB_TASK_TYPE and isinstance(row.get("lineageId"), str):
            versions.setdefault(row["lineageId"], []).append(row)
    return sorted((_flat(group) for group in versions.values()), key=lambda step: (int(step.get("stepOrder") or 0), step["stepKey"]))


def _checklist_meta(row: dict[str, Any]) -> dict[str, Any]:
    value = _metadata_of(row).get(SUMMARY_KEY)
    return value if isinstance(value, dict) else {}


def has_checklist(story: dict[str, Any]) -> bool:
    """True once a sync has written the counts on the Story's version: that write is the last thing ``sync_checklist`` does, so a Story without it has none or a partial one."""
    return bool(_checklist_meta(story))


def _flat(group: list[dict[str, Any]]) -> dict[str, Any]:
    """One step from its versions of the sub-task Item: the newest is the step; every version's entry is its history."""
    ordered = sorted(group, key=lambda row: int(row.get("versionNumber") or 0))
    current = ordered[-1]
    meta = _checklist_meta(current)
    entry = meta.get("entry") if isinstance(meta.get("entry"), dict) else {}
    return {
        "id": current["lineageId"], "itemId": current["id"], "storyLineageId": current.get("parentLineageId"), "stepKey": meta.get("stepKey"),
        "stepOrder": meta.get("stepOrder", 0), "templateVersion": meta.get("templateVersion"), "title": current.get("title"), "command": meta.get("command"),
        "state": current.get("status"), "actorKind": entry.get("actorKind"), "actorLabel": entry.get("actorLabel"), "actorSub": entry.get("actorSub"),
        "onBehalfOf": entry.get("onBehalfOf"), "instruction": entry.get("instruction"),
        "changedAt": entry.get("at") or current.get("versionCreatedAt"), "reason": entry.get("reason"), "note": entry.get("note"),
        "evidence": entry.get("evidence"), "storyVersion": entry.get("storyVersion"), "changeKind": entry.get("changeKind"), "history": _history_of(ordered), "versionNumber": int(current.get("versionNumber") or len(ordered)),
        "notes": [note for note in (meta.get("notes") or []) if isinstance(note, dict)], "manual": meta.get(MANUAL_FLAG),
    }


def _history_of(ordered: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The state changes, oldest first. A version that only added a note repeats the entry before it and is not a change."""
    history: list[dict[str, Any]] = []
    for row in ordered:
        entry = _checklist_meta(row).get("entry") or {}
        if not history or history[-1] != entry:
            history.append(entry)
    return history


def summary_of(rows: list[dict[str, Any]], procedure: Procedure = DEFAULT_PROCEDURE) -> dict[str, Any]:
    counts = {state: sum(1 for row in rows if row.get("state") == state) for state in STATES}
    required = set(required_keys(procedure))
    return {
        "templateVersion": TEMPLATE_VERSION,
        "total": len(rows),
        **counts,
        "requiredOpen": [row["stepKey"] for row in rows if row.get("state") == OPEN and row["stepKey"] in required],
    }


def progress_text(summary: dict[str, Any], stale: int = 0) -> str:
    """The card line, for example ``4/9 · 2 skipped``: closed with a done or not-applicable answer over all, then the skipped count.

    ``stale`` is for ``stories procedure show``: done steps recorded against an earlier version are not counted as answered, and the line says how many."""
    answered = int(summary.get("done") or 0) + int(summary.get("not_applicable") or 0) - stale
    text = f"{answered}/{int(summary.get('total') or 0)}"
    return text + (f" · {summary['skipped']} skipped" if summary.get("skipped") else "") + (f" · {stale} stale" if stale else "")


def _metadata_of(row: dict[str, Any]) -> dict[str, Any]:
    value = row.get("metadata")
    if isinstance(value, str):
        try:
            value = json.loads(value) if value else {}
        except json.JSONDecodeError:
            value = {}
    return dict(value) if isinstance(value, dict) else {}


def refresh_summary(client, lineage: str, rows: list[dict[str, Any]], *, now: str | None = None, procedure: Procedure | None = None, latest: dict[str, Any] | None = None) -> dict[str, Any]:
    """Keeps the counts on the Story's latest version so a board card shows progress with no extra query, and, when the Story has the Fact-check step, the
    status of each cited passage (``claim_statuses``) for the console's claim list. Written only when they changed."""
    from .story_reporting import latest_story_version

    summary = summary_of(rows, procedure or procedure_of(client))
    latest = latest or latest_story_version(client, lineage)
    metadata = metadata_to_change(latest)
    claims = None
    if any(row.get("stepKey") == FACT_CHECK_KEY for row in rows):
        from .story_citation_check import claim_statuses

        claims = claim_statuses(metadata, str(latest.get("bodyMarkus") or ""))
    if metadata.get(SUMMARY_KEY) != summary or (claims is not None and metadata.get(CLAIMS_KEY) != claims):
        metadata[SUMMARY_KEY] = summary
        if claims is not None:
            metadata[CLAIMS_KEY] = claims
        # updatedAt moves with it: the board reads "changed since" by that time, so the card shows the new progress.
        client.update_record("Item", {"id": latest["id"], "updatedAt": now or utc_now(), "metadata": to_aws_json(metadata)})
    return summary


def _entry(state: str, actor: dict[str, Any], now: str, *, reason=None, note=None, evidence=None, story_version=None, instruction=None, change_kind=None) -> dict[str, Any]:
    """``instruction`` is the person an agent acted for and that person's words (``{"person", "quote"}``), recorded with the change. ``change_kind`` is, for a skip,
    the kind of change the version it was made for is against the version before it (``story_change_kind``)."""
    instruction = instruction or {}
    return {key: value for key, value in {
        "at": now, "state": state, "actorKind": actor["kind"], "actorLabel": actor.get("label"), "actorSub": actor.get("sub"),
        "onBehalfOf": instruction.get("person"), "instruction": instruction.get("quote"),
        "reason": reason, "note": note, "evidence": evidence, "storyVersion": story_version, "changeKind": change_kind,
    }.items() if value not in (None, "")}


def _new_row(lineage: str, key: str, procedure: Procedure = DEFAULT_PROCEDURE) -> dict[str, Any]:
    step = procedure.by_key[key]
    return {
        "id": step_id(lineage, key), "storyLineageId": lineage, "stepKey": key, "stepOrder": step_order(key, procedure),
        "templateVersion": TEMPLATE_VERSION, "title": step.title, "command": step.command.replace("{story}", lineage), "history": [], "notes": [],
        "versionNumber": 0, MANUAL_FLAG: step.manual,
    }


def record_manual_flag_on_steps_that_lack_it(client, lineage: str, rows: dict[str, dict[str, Any]], procedure: Procedure, *, apply: bool = True) -> list[str]:
    """Whether marking a step done needs a findings note is the procedure's ``manual``, and the console reads it from the step's own record. A step written before
    the record carried it gets it here, once, on its newest version in place (no new version: nothing about the step changed). Returns the keys it was recorded on."""
    lacking = {key: row for key, row in rows.items() if row.get(MANUAL_FLAG) is None and key in procedure.by_key}
    if not lacking:
        return []
    if apply:
        newest_version_of_each_step: dict[str, dict[str, Any]] = {}
        for stored in client.list_by_index(INDEX, lineage):
            if stored.get("type") != SUB_TASK_TYPE or not isinstance(stored.get("lineageId"), str):
                continue
            newest = newest_version_of_each_step.get(stored["lineageId"])
            if newest is None or int(stored.get("versionNumber") or 0) > int(newest.get("versionNumber") or 0):
                newest_version_of_each_step[stored["lineageId"]] = stored
    for key, row in lacking.items():
        row[MANUAL_FLAG] = procedure.by_key[key].manual
        if apply:
            stored = newest_version_of_each_step.get(row["id"])
            if stored is None:
                continue
            metadata = _metadata_of(stored)
            metadata[SUMMARY_KEY] = {**_checklist_meta(stored), MANUAL_FLAG: row[MANUAL_FLAG]}
            client.update_record("Item", {"id": stored["id"], "metadata": to_aws_json(metadata)})
    return sorted(lacking)


def _apply(row: dict[str, Any], state: str, actor: dict[str, Any], now: str, *, reason=None, note=None, evidence=None, story_version=None, instruction=None,
           change_kind=None) -> dict[str, Any]:
    """``story_version`` is the number of the Story version the change was made against (see ``newsroom_process.resolve`` for what goes stale)."""
    entry = _entry(state, actor, now, reason=reason, note=note, evidence=evidence, story_version=story_version, instruction=instruction, change_kind=change_kind)
    return {
        **row, "state": state, "actorKind": actor["kind"], "actorLabel": actor.get("label"), "actorSub": actor.get("sub"),
        "onBehalfOf": entry.get("onBehalfOf"), "instruction": entry.get("instruction"),
        "changedAt": now, "reason": reason, "note": note, "evidence": evidence, "storyVersion": story_version, "changeKind": entry.get("changeKind"), "history": [*row.get("history", []), entry],
        "versionNumber": int(row.get("versionNumber") or 0) + 1, "written": {"by": entry.get("actorLabel") or entry.get("actorSub"), "at": now, "reason": reason or note or state},
    }


def _write(client, row: dict[str, Any], *, supersede: bool = True, provenance: dict | None = None, note_added: bool = False) -> None:
    """Writes the step's newest change as the next version of its sub-task Item (versions are the history). The version before it is marked
    superseded unless ``supersede`` is False (a role that may create Items but not update them); the newest version is the step either way.
    A version carries the state entry of the last change and the step's whole log of notes, so a note adds a version and changes no state."""
    number = int(row["versionNumber"])
    entry = row["history"][-1]
    written = row["written"]
    state = row["state"]
    payload = {
        "id": f"{row['id']}-v{number}", "lineageId": row["id"], "versionNumber": number, "versionState": "current", "versionCreatedAt": written["at"],
        "versionCreatedBy": written["by"], "changeReason": written["reason"],
        "type": SUB_TASK_TYPE, "status": state, "typeStatus": f"{SUB_TASK_TYPE}#{state}", "slug": row["id"], "title": row["title"],
        "sortTitle": f"{int(row['stepOrder']):03d}", "parentLineageId": row["storyLineageId"], "updatedAt": written["at"],
        "metadata": to_aws_json({SUMMARY_KEY: {
            "stepKey": row["stepKey"], "stepOrder": row["stepOrder"], "templateVersion": row["templateVersion"], "command": row.get("command"), "entry": entry,
            "notes": row.get("notes") or [], "change": "note" if note_added else "state",
            **({MANUAL_FLAG: row[MANUAL_FLAG]} if row.get(MANUAL_FLAG) is not None else {}),
            **({BULK_MIGRATION_FLAG: True} if _step_writes_belong_to_a_bulk_migration.get() else {}),
        }}),
    }
    if provenance:
        from uuid import uuid4
        payload.update(provenance=provenance, operationId=str(uuid4()))
    if number > 1:
        payload["previousVersionId"] = f"{row['id']}-v{number - 1}"
    client.create_record("Item", {key: value for key, value in payload.items() if value is not None})
    if number > 1 and supersede:
        client.update_record("Item", {"id": f"{row['id']}-v{number - 1}", "versionState": "superseded"})


def evidence_text(key: str, facts: dict[str, Any]) -> str:
    """What proves the step, as a short reference to a record."""
    if key == "choose":
        return f"Story is at the {facts['stage']} stage"
    if key == "direction":
        return "Assignment " + next((a["id"] for a in facts["assignments"] if a["hasDirection"]), "?")
    if key == "research":
        return "Assignment " + next((a["id"] for a in facts["assignments"] if a["hasResearchPacket"]), "?") + " research packet"
    if key == "outline":
        marker = facts["metadata"].get("outline") or {}
        return f"Item {marker.get('versionId') or facts['versionId']} outline marker"
    if key == "draft":
        return f"Item {facts['versionId']} (version {facts['versionNumber']})"
    if key == "copy_edit":
        return f"Editorial check of Item {facts['versionId']}"
    if key == FACT_CHECK_KEY:
        from .story_citation_check import citation_check_evidence

        return citation_check_evidence(facts["metadata"], facts["body"])[1]
    if key == "illustration":
        from .story_illustration import cover_evidence

        return cover_evidence(facts.get("illustration"))[1]
    if key == RATED_KEY:
        from .story_rating import rating_evidence

        return rating_evidence(facts.get("rating"))[1]
    if key == RELATED_KEY:
        from .story_related_content import related_evidence

        return related_evidence(facts.get("related"))[1]
    if key == PUBLISH_KEY:
        return "Story is published"
    return f"Item {facts['versionId']}"


def _reopened_by_person(row: dict[str, Any]) -> bool:
    history = row.get("history") or []
    return bool(history) and history[-1].get("state") == OPEN and history[-1].get("actorKind") == ACTOR_PERSON


def sync_checklist(client, lineage: str, *, facts: dict[str, Any] | None = None, assessment: dict[str, Any] | None = None,
                   now: str | None = None, write_summary: bool = True, story: dict[str, Any] | None = None, read_cover: bool = True,
                   as_record: bool | None = None, wakes_nobody: bool = False) -> dict[str, Any]:
    """``wakes_nobody`` is for a bulk migration of the board: every step version this call writes is marked, and the Item change feed makes no step change of it.

    Brings the Story's checklist up to date once, after a change: creates a missing item (the whole checklist for a new Story, a new
    template step for an unpublished one), marks an open item done when its evidence exists, and refreshes the summary.

    A published Story gets no new template steps: its checklist is a record of what happened. An item a person reopened is not marked done
    again by evidence, and an item already skipped, not applicable or done is left as it is.

    ``story`` is the Story's row when the caller has just created it: the lineage index is eventually consistent and may not hold it yet, so the row is used as it is.

    ``as_record`` says whether a published Story's checklist is only a record of what happened (no new template steps). Left out, it is the Story's stage: a published
    Story that has a checklist is a record. ``require_checklist_closed`` passes False: the version being published is not a record, so a template step it has no
    item for is created (open, or done where the records prove it) and then judged like any other step."""
    if wakes_nobody:
        marked = _step_writes_belong_to_a_bulk_migration.set(True)
        try:
            return sync_checklist(client, lineage, facts=facts, assessment=assessment, now=now, write_summary=write_summary, story=story, read_cover=read_cover,
                                  as_record=as_record)
        finally:
            _step_writes_belong_to_a_bulk_migration.reset(marked)
    now = now or utc_now()
    facts = facts or story_facts(client, lineage, versions=[story] if story else None, read_cover=read_cover, skip_early_cover=True)   # the sync runs on every change: an early Story's cover stays unread (and so unknown, never missing)
    if facts.get("localizationOf"):
        # A translation's rows are written by the run, the import or the correction that saved its version (``record_translation_steps``), or by a person; the
        # Story template (research, draft, review lenses, cover, rating) does not describe it, and the records it reads are the original's.
        translation_steps, procedure_of_the_translation = read_steps(client, lineage), translation_procedure(procedure_of(client))
        record_manual_flag_on_steps_that_lack_it(client, lineage, {row["stepKey"]: row for row in translation_steps}, procedure_of_the_translation, apply=write_summary)
        return {"created": [], "completed": [], "summary": summary_of(translation_steps, procedure_of_the_translation)}
    procedure = Procedure.from_spec(facts.get("procedureSpec"))
    related = facts.get("related") or {}
    if related.get("needsRefresh") and write_summary:
        # The suggestions are computed once per version, when the draft exists: stored on the version, and the References that match well are linked.
        try:
            from .story_related_content import inputs_for, refresh
            from .story_reporting import current_story_version

            version_row = story or current_story_version(client, lineage)
            refresh(client, lineage, version_row, now=now)
            facts["related"] = inputs_for(client, lineage, version_row, draft_exists=True)
            assessment = None
        except Exception as error:  # noqa: BLE001 - the suggestions follow the write; the step stays open until they can be computed
            print(f"related\tsuggestions not computed\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)
    assessment = assessment or assess(facts)
    states = {row["key"]: row.get("evidence", row["state"]) for row in assessment["steps"]}   # what the records prove, never the stored answer
    version = int(facts["versionNumber"])
    rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    kept_as_record = (facts["stage"] == "published" and bool(rows)) if as_record is None else as_record   # a published Story that has a checklist gets no new template steps
    created, completed = [], []
    record_manual_flag_on_steps_that_lack_it(client, lineage, rows, procedure, apply=write_summary)
    reopened = reopen_after_text_edit(client, lineage, rows, procedure, version, now=now, story=story, supersede=write_summary)
    for step in template_steps(procedure):
        existing = rows.get(step.key)
        if existing is None:
            if kept_as_record:
                continue
            if states.get(step.key) == EVIDENCE_NOT_APPLICABLE:
                continue   # a Story type the step is not required for has no item for it (it joins the checklist if the type changes)
            if facts["stage"] == "published" and step.key in ADDED_AFTER_PUBLISH_KEYS and states.get(step.key) != DONE:
                continue   # published before the step existed: the record gets no failing item; a revision closes it (see require_checklist_closed)
            row = _new_row(lineage, step.key, procedure)
            if states.get(step.key) == DONE:
                row = _apply(row, STEP_DONE, evidence_actor(step.key), now, evidence=evidence_text(step.key, facts), story_version=version)
                completed.append(step.key)
            else:
                row = _apply(row, OPEN, TEMPLATE_ACTOR, now, story_version=version)
            _write(client, row, supersede=write_summary)
            rows[step.key] = row
            created.append(step.key)
        elif existing["state"] == OPEN and states.get(step.key) == DONE and not _reopened_by_person(existing):
            row = _apply(existing, STEP_DONE, evidence_actor(step.key), now, evidence=evidence_text(step.key, facts), story_version=version)
            _write(client, row, supersede=write_summary)
            rows[step.key] = row
            completed.append(step.key)
        elif (existing["state"] == STEP_DONE and step.versioned and not step.manual and states.get(step.key) == DONE
              and existing.get("storyVersion") != version and not _reopened_by_person(existing)):
            # A versioned step the records can prove (the copy edit) whose evidence now holds for a newer version: record it again for that version.
            row = _apply(existing, STEP_DONE, evidence_actor(step.key), now, evidence=evidence_text(step.key, facts), story_version=version)
            _write(client, row, supersede=write_summary)
            rows[step.key] = row
            completed.append(step.key)
    ordered = sorted(rows.values(), key=lambda row: (int(row.get("stepOrder") or 0), row["stepKey"]))
    # The research worker's role may create Items but not update them: it leaves the card summary (and the old version's mark) for the next change by an editor.
    summary = refresh_summary(client, lineage, ordered, now=now, procedure=procedure, latest=story) if write_summary else summary_of(ordered, procedure)
    return {"created": created, "completed": completed, "reopened": reopened, "summary": summary}


def reopen_after_save(client, record: dict[str, Any], versions: list[dict[str, Any]]) -> list[str]:
    """Called by ``save_story_version`` once, right after a version is saved: the steps that reviewed an earlier text reopen when this version edits it
    (``reopen_after_text_edit``), and the card's summary counts them. Nothing is done for a Story with no checklist or for a translation (its rows are written by the
    run or the correction that saved it). ``versions`` are the Story's versions before this save. A failure prints one line to stderr and never changes the save."""
    try:
        from .authored_editions import is_authored
        from .item_language import localization_original

        if localization_original(record, getattr(client, "tenant_id", None)) is not None and not is_authored(record):
            return []
        lineage = record["lineageId"]
        rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
        if not rows:
            return []
        procedure = procedure_of(client)
        now = utc_now()
        reopened = reopen_after_text_edit(client, lineage, rows, procedure, int(record["versionNumber"]), now=now, story=record, versions=versions)
        if reopened:
            refresh_summary(client, lineage, sorted(rows.values(), key=lambda row: (int(row.get("stepOrder") or 0), row["stepKey"])), now=now, procedure=procedure, latest=record)
        return reopened
    except Exception as error:  # noqa: BLE001 - the checklist follows the save; the save stands
        print(f"checklist\tnot reopened\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)
        return []


def sync_quietly(client, lineage: str, *, facts=None, assessment=None, write_summary: bool = True, read_cover: bool = True, story: dict[str, Any] | None = None,
                 wakes_nobody: bool = False) -> dict[str, Any] | None:
    """``sync_checklist`` for a write that has already happened: a failure prints one line to stderr and never changes the write's result."""
    try:
        return sync_checklist(client, lineage, facts=facts, assessment=assessment, write_summary=write_summary, read_cover=read_cover, story=story,
                              wakes_nobody=wakes_nobody)
    except Exception as error:  # noqa: BLE001 - the checklist follows the write; the write stands
        print(f"checklist\tnot updated\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)
        return None


def ensure_for_new_story(client, lineage: str) -> dict[str, Any] | None:
    """Called by every path that creates a Story, once, right after the Story exists, under a role that can read the site's documents (the checklist follows the site's procedure)."""
    return sync_quietly(client, lineage)


def _current_version_number(client, lineage: str) -> int | None:
    """The number of the Story's current version, recorded with a change so a later version can tell the record is of an earlier one. None if unreadable."""
    from .story_reporting import current_story_version

    try:
        return int(current_story_version(client, lineage).get("versionNumber") or 0) or None
    except Exception:  # noqa: BLE001
        return None


def skipped_version_and_change_kind(client, lineage: str) -> tuple[int, str]:
    """``(the current version's number, the kind of change it is against the version before it)`` for a skip: one index read of the lineage's versions."""
    from .story_change_kind import change_kind
    from .story_reporting import _current_of, story_versions

    versions = story_versions(client, lineage)
    if not versions:
        raise ChecklistError(f"No story found for lineage {lineage}.")
    current = _current_of(versions)
    number = int(current.get("versionNumber") or 1)
    previous = next((row for row in versions if int(row.get("versionNumber") or 0) == number - 1), None)
    return number, change_kind(previous, current)


def skip_label(row: dict[str, Any], current_version: int | None) -> str | None:
    """How a skip carried onto a later version is shown: ``skipped on v3 (picture only): <reason>``, so its reason is never read as one about the current
    version. None for a skip made on the current version, or for a row that is not skipped."""
    from .story_change_kind import CHANGE_KIND_WORDS

    if row.get("state") != SKIPPED or current_version is None or row.get("storyVersion") == current_version:
        return None
    version = row.get("storyVersion")
    kind = CHANGE_KIND_WORDS.get(row.get("changeKind") or "")
    on = f"v{version}" if version is not None else "an earlier version (not recorded)"
    return f"skipped on {on}{f' ({kind})' if kind else ''}: {row.get('reason') or ''}"


#: Who reopens a step whose version's text was edited afterwards.
TEXT_EDIT_ACTOR = {"kind": ACTOR_SYSTEM, "label": "Automatically, the text was edited after the skip"}
TEXT_EDIT_REVIEW_ACTOR = {"kind": ACTOR_SYSTEM, "label": "Automatically, the text was edited after the review"}


def _reads_the_text(procedure: Procedure, key: str) -> bool:
    """A done answer about the text: the copy edit, the review lenses and a translation's human review. The cover is not text (the illustration step), and the citation
    check is judged from the version's own text at the gate (``fact_check_problem``), so neither is reopened here on a done answer."""
    step = procedure.by_key.get(key)
    return step is not None and step.versioned and key not in (ILLUSTRATION_KEY, FACT_CHECK_KEY)


def reopen_after_text_edit(client, lineage: str, rows: dict[str, dict[str, Any]], procedure: Procedure, number: int, *, now: str,
                           story: dict[str, Any] | None = None, supersede: bool = True, done_too: bool = True, versions: list[dict[str, Any]] | None = None) -> list[str]:
    """Reopens each step whose answer was about an earlier text, when a version since then is a **rewrite** that edits that text (Ryan, 2026-12-15: "we should be
    able to make little tweaks to articles without redoing the whole entire checklist"; this replaces his earlier rule that any text edit reopens them). A tweak,
    the default of every save, keeps the copy edit, the review lenses and the skips as they were, on a live Story and on a draft; the person or agent who saves a
    rewrite says so (``story_change_kind.REWRITE``), and a rewrite anywhere in the chain of versions since the answer was recorded counts. Two kinds of stored answer read the text: a skip of a ``versioned`` step, and a ``done`` of a step that
    ``_reads_the_text`` (copy edit, the review lenses, a translation's human review). Each is compared with the version it was recorded for (``storyVersion``) by the
    text fingerprint of ``story_change_kind``: a picture-only or metadata-only change keeps it (PPY-a2c230). A skip or a done with no recorded version cannot be
    compared with an earlier text, so it reopens when the current version is itself a text edit against the version before it. ``number`` is the current version's;
    ``story`` is its row when the caller has just written it (the lineage index may not hold it yet). ``rows`` is changed in place; returns the keys reopened.
    ``versions`` is the Story's versions when the caller has them (no index read then). ``done_too`` is False for a translation, whose review the gate holds to its version. Runs in ``sync_checklist``, once after a write; the publish gate then reads the open step. One index read of the versions, made only when an answer is there to judge."""
    from .story_change_kind import TEXT_EDITED, change_kind, is_rewrite, rewrite_between
    from .story_reporting import story_versions

    def judged(row: dict[str, Any]) -> bool:
        key, state = row["stepKey"], row.get("state")
        if state == SKIPPED:
            return key in procedure.by_key and procedure.by_key[key].versioned
        return done_too and state == STEP_DONE and _reads_the_text(procedure, key)

    candidates = [row for row in rows.values() if judged(row) and (row.get("storyVersion") is None or int(row["storyVersion"]) != number)]
    if not candidates or number < 2:
        return []
    by_number = {int(row.get("versionNumber") or 0): row for row in (versions if versions is not None else story_versions(client, lineage))}
    if story is not None:
        by_number[int(story.get("versionNumber") or number)] = story
    current = by_number.get(number)
    if current is None:
        return []
    earlier = [n for n in by_number if n < number]
    before_current = by_number[max(earlier)] if earlier else None
    reopened = []
    for row in candidates:
        recorded = row.get("storyVersion")
        skipped = row["state"] == SKIPPED
        what = "skip" if skipped else "review"
        given = f"reason given then: {row.get('reason') or 'none'}" if skipped else f"findings then: {row.get('note') or 'none'}"
        if recorded is None:
            if change_kind(before_current, current) != TEXT_EDITED or not is_rewrite(current):
                continue
            note = f"Reopened: version {number} edits the text, and the {what} on this step has no recorded version to show it was for this text ({given})."
        else:
            baseline = by_number.get(int(recorded))
            if baseline is None or change_kind(baseline, current) != TEXT_EDITED or not rewrite_between(by_number, int(recorded), number):
                continue
            note = f"Reopened: version {number} edits the text that the {what} on version {recorded} was for ({given})."
        changed = _apply(row, OPEN, TEXT_EDIT_ACTOR if skipped else TEXT_EDIT_REVIEW_ACTOR, now, story_version=number, note=note)
        _write(client, changed, supersede=supersede)
        rows[row["stepKey"]] = changed
        reopened.append(row["stepKey"])
    return reopened


ILLUSTRATION_KEY = "illustration"


def illustration_resolution(lineage: str) -> str:
    """How to resolve an unresolved Illustration, in the words every refusal uses."""
    return (
        "Give the Story a stored cover: a stock picture picked in the newsroom's Cover image, or a figure (`papyrus figures render`, then "
        f"`papyrus stories save-revision-from-files {lineage} --version-id <version-id> --body-file draft.md --images ./pictures`, with the cover as front matter `image`); the step then closes by itself. "
        f"Or a person records an exception: `papyrus stories steps complete {lineage} --step illustration --state skipped --reason <why>`."
    )


def _illustration_rules(client, lineage: str, key: str, state: str, actor: dict[str, Any], evidence: str | None) -> str | None:
    """The two rules only Illustration has: it is done only when the records prove it (never by hand), and an exception is a person's decision.
    Returns the evidence reference to record when it is done."""
    if key != ILLUSTRATION_KEY:
        return evidence
    if state == STEP_DONE:
        from .story_illustration import DONE as COVER_DONE, cover_evidence

        found, text = cover_evidence(story_facts(client, lineage).get("illustration"))
        if found != COVER_DONE:
            raise ChecklistError(f"Illustration cannot be marked done by hand: {text}. {illustration_resolution(lineage)}")
        return text
    return evidence


FACT_CHECK_KEY = "fact_check"


def _fact_check_rules(client, lineage: str, key: str, state: str, actor: dict[str, Any], evidence: str | None) -> str | None:
    """The two rules the Fact-check step shares with Illustration: it is done only when a passing citation check of the current text is recorded (never by
    hand), and an exception is a person's decision. Returns the evidence reference to record when it is done."""
    if key != FACT_CHECK_KEY:
        return evidence
    from .story_citation_check import DONE as CHECKED, citation_check_evidence, resolution

    if state == STEP_DONE:
        facts = story_facts(client, lineage)
        found, text = citation_check_evidence(facts["metadata"], facts["body"])
        if found != CHECKED:
            raise ChecklistError(f"Fact-check cannot be marked done by hand: {text}. {resolution(lineage)}")
        return text
    return evidence


RATED_KEY = "rated"


def rated_resolution(lineage: str) -> str:
    """How to resolve an unrated Story, in the words every refusal uses."""
    return f"An editor rates the Story: `papyrus stories set-rating {lineage} --version-id <version-id> --revision <revision> --stars N` (N from 1 to 5); the step then closes by itself."


def _rated_rules(client, lineage: str, key: str, state: str, evidence: str | None) -> str | None:
    """The one rule only Rated has: it is closed only by the rating itself. It is done only when the records prove it, and it has no exception: a Story
    a site requires rated is rated, never skipped. Returns the evidence reference to record when it is done."""
    if key != RATED_KEY:
        return evidence
    if state == STEP_DONE:
        from .story_rating import DONE as RATED_DONE, rating_evidence

        found, text = rating_evidence(story_facts(client, lineage).get("rating"))
        if found != RATED_DONE:
            raise ChecklistError(f"Rated cannot be marked done by hand: {text}. {rated_resolution(lineage)}")
        return text
    if state in NEEDS_REASON:
        raise ChecklistError(f"Rated cannot be {state.replace('_', ' ')}: a site that requires a rating publishes only rated Stories. {rated_resolution(lineage)}")
    return evidence


def _concepts_rules(client, lineage: str, key: str, state: str, evidence: str | None) -> str | None:
    """The concepts step is done only when at least one Concept tag of the Story shows on its live page (the Concept is accepted and its page is published): a tag
    that shows nothing is not an association a reader sees. Read from stored data. A skip with a reason is unchanged. Returns the evidence to record."""
    if key != "concepts" or state != STEP_DONE:
        return evidence
    from .concept_pages import checklist_words, story_tag_report, tags_that_show

    reports = story_tag_report(client, lineage)
    shown = tags_that_show(reports)
    if not shown:
        raise ChecklistError(f"Concepts cannot be marked done: {checklist_words(reports)}")
    return evidence or "Tags that show on the live page: " + ", ".join(row["name"] for row in shown)


RELATED_KEY = "related_content"


def related_resolution(lineage: str) -> str:
    return (f"Link what the suggestions name (`papyrus stories links suggest {lineage}`): the step then closes by itself. A person or agent can record an exception instead: "
            f"`papyrus stories steps complete {lineage} --step {RELATED_KEY} --state skipped --reason <why>`; the reason stays on the record.")


def _related_rules(client, lineage: str, key: str, state: str, evidence: str | None) -> str | None:
    """Related content is measured: it is done only when the Story's stored links prove it. A skip with a reason is the exception and stays allowed."""
    if key != RELATED_KEY or state != STEP_DONE:
        return evidence
    from .story_related_content import DONE as RELATED_DONE, current_inputs, related_evidence
    from .story_reporting import current_story_version

    found, text = related_evidence(current_inputs(client, lineage, current_story_version(client, lineage)))
    if found != RELATED_DONE:
        raise ChecklistError(f"Related content cannot be marked done by hand: {text}. {related_resolution(lineage)}")
    return text


def agent_review_instruction(key: str, state: str, actor: dict[str, Any], instruction: dict[str, Any] | None) -> dict[str, str] | None:
    """The person's instruction to record with a change, or None when none was given. It is a record and never a condition: an agent in a person's session closes a review
    step as that person may (Ryan, 2026-12-14), and the person and their words are kept when it names them."""
    person = str((instruction or {}).get("person") or "").strip()
    quote = str((instruction or {}).get("quote") or "").strip()
    return {"person": person, "quote": quote} if person and quote else None


def set_step(client, lineage: str, key: str, state: str, *, actor: dict[str, Any], reason: str | None = None, note: str | None = None,
             evidence: str | None = None, now: str | None = None, instruction: dict[str, Any] | None = None) -> dict[str, Any]:
    """Marks one step done, skipped, not applicable, or open again, and records who did it and when.

    ``actor`` is ``{"kind": "person" | "agent", "label": ..., "sub": ...}``. A skip or a not-applicable answer needs a reason; a manual step
    (a review lens) needs a findings note to be done; ``instruction`` (``{"person", "quote"}``) is the person an agent
    acts for and their words, recorded when given."""
    procedure, translation = procedure_for_lineage(client, lineage)
    step = procedure.by_key.get(key)
    if step is None:
        raise ChecklistError(f"Unknown step {key!r}. The steps are: {', '.join(item.key for item in template_steps(procedure))}.")
    if state not in STATES:
        raise ChecklistError(f"The state must be one of {', '.join(STATES)}.")
    if actor.get("kind") not in (ACTOR_PERSON, ACTOR_AGENT) or not str(actor.get("label") or actor.get("sub") or "").strip():
        raise ChecklistError("A change needs an actor: a person or an agent, with a name.")
    reason = (reason or "").strip() or None
    note = (note or "").strip() or None
    if state in NEEDS_REASON and not reason:
        raise ChecklistError(f"Marking step '{key}' {state.replace('_', ' ')} needs a reason.")
    if state == STEP_DONE and step.manual and not note:
        raise ChecklistError(f"Marking step '{key}' done needs a short findings note.")
    instruction = agent_review_instruction(key, state, actor, instruction)
    evidence = _illustration_rules(client, lineage, key, state, actor, evidence)
    evidence = _fact_check_rules(client, lineage, key, state, actor, evidence)
    evidence = _rated_rules(client, lineage, key, state, evidence)
    evidence = _concepts_rules(client, lineage, key, state, evidence)
    evidence = _related_rules(client, lineage, key, state, evidence)
    now = now or utc_now()
    rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    if not rows and not translation:
        sync_checklist(client, lineage, now=now)
        rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    existing = rows.get(key)
    if existing is None and step.status != LIVE:
        raise ChecklistError(f"Step '{key}' is not live in the procedure yet, so it has no checklist item.")
    if state == SKIPPED:   # a skip records the version it was made for and what kind of change that version was
        story_version, change_kind = skipped_version_and_change_kind(client, lineage)
    else:
        story_version, change_kind = _current_version_number(client, lineage), None
    row = _apply(existing or _new_row(lineage, key, procedure), state, actor, now, reason=reason, note=note, evidence=evidence, story_version=story_version,
                 instruction=instruction, change_kind=change_kind)
    _write(client, row, provenance=actor.get("provenance"))
    rows[key] = row
    if not translation:   # a translation has no board card to show progress on
        refresh_summary(client, lineage, sorted(rows.values(), key=lambda item: (int(item.get("stepOrder") or 0), item["stepKey"])), now=now)
    return row


def add_note(client, lineage: str, key: str, text: str, *, actor: dict[str, Any], now: str | None = None, supersede: bool = True) -> dict[str, Any]:
    """Adds a note to a step, whatever its state, for context later. Notes only accumulate: each is who (a person or an agent, by name), when and its
    text, newest last; there is no way to edit or delete one, and a correction is a new note. The step's state, reason and findings do not change.
    A note is one more version of the step's sub-task Item (created, never updated), so versions still record who and when."""
    procedure, translation = procedure_for_lineage(client, lineage)
    if procedure.by_key.get(key) is None:
        raise ChecklistError(f"Unknown step {key!r}. The steps are: {', '.join(item.key for item in template_steps(procedure))}.")
    if actor.get("kind") not in (ACTOR_PERSON, ACTOR_AGENT) or not str(actor.get("label") or actor.get("sub") or "").strip():
        raise ChecklistError("A note needs an author: a person or an agent, with a name.")
    text = (text or "").strip()
    if not text:
        raise ChecklistError("A note needs some text.")
    now = now or utc_now()
    rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    if not rows and not translation:
        sync_checklist(client, lineage, now=now)
        rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    existing = rows.get(key)
    if existing is None:
        raise ChecklistError(f"Step '{key}' is not live in the procedure yet, so it has no checklist item.")
    note = {k: v for k, v in {"at": now, "actorKind": actor["kind"], "actorLabel": actor.get("label"), "actorSub": actor.get("sub"), "text": text}.items() if v}
    row = {**existing, "notes": [*existing.get("notes", []), note], "versionNumber": int(existing.get("versionNumber") or 0) + 1,
           "written": {"by": actor.get("label") or actor.get("sub"), "at": now, "reason": f"note: {text[:80]}"}}
    _write(client, row, supersede=supersede, provenance=actor.get("provenance"), note_added=True)
    return row


def notes_text(rows: list[dict[str, Any]]) -> str:
    """The step notes as plain text for an agent's context (the context pack): one block per step that has notes, oldest first."""
    blocks = []
    for row in rows:
        notes = row.get("notes") or []
        if not notes:
            continue
        lines = [f"Notes on the step {row['stepKey']} ({row.get('title') or row['stepKey']}), oldest first:"]
        lines += [f"- {note.get('actorLabel') or note.get('actorSub') or 'someone'} ({note.get('actorKind') or 'unknown'}), {note.get('at')}: {note.get('text')}" for note in notes]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def mark_imported(client, lineage: str, source: str, *, now: str | None = None) -> bool:
    """A Story that was imported (not written in the newsroom) gets a checklist with every step marked not applicable, reason ``imported from <source>``,
    except publishing and the review of readers (``review_people``): those stay open, so a person reads the Story and ticks the review before it publishes
    (required wherever the site's procedure requires it). Nothing is touched when the Story already has a checklist. Returns whether it made one."""
    now = now or utc_now()
    if read_steps(client, lineage):
        return False
    actor = {"kind": ACTOR_SYSTEM, "label": "Automatically, from the import"}
    rows = []
    procedure = procedure_of(client)
    for step in template_steps(procedure):
        row = _new_row(lineage, step.key, procedure)
        stays_open = step.key in (PUBLISH_KEY, SITE_REVIEW_KEY)
        row = _apply(row, OPEN if stays_open else NOT_APPLICABLE, TEMPLATE_ACTOR if stays_open else actor, now,
                     reason=None if stays_open else f"imported from {source}", story_version=_current_version_number(client, lineage))
        _write(client, row)
        rows.append(row)
    refresh_summary(client, lineage, rows, now=now)
    return True


def mark_imported_quietly(client, lineage: str, source: str) -> None:
    """``mark_imported`` for an import that has already saved the Story: a failure prints one line to stderr and never fails the import."""
    try:
        mark_imported(client, lineage, source)
    except Exception as error:  # noqa: BLE001
        print(f"checklist\tnot updated\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)


def review_step_key(rows: list[dict[str, Any]]) -> str:
    """The review step of a lineage's own checklist: ``human_review`` for a translation (its rows are the translation template's, which alone has ``translate``),
    otherwise the review of readers. Read from the rows of the lineage itself, never from the original's."""
    return HUMAN_REVIEW_KEY if any(row.get("stepKey") == TRANSLATE_KEY for row in rows) else SITE_REVIEW_KEY


def review_stamp(rows: list[dict[str, Any]], version_number: int) -> dict[str, Any] | None:
    """The human review stamp of one version of a lineage, read from that lineage's own checklist rows, or None.

    The lineage's review step (``review_step_key``) is done against exactly ``version_number``, by a person, or by an agent in a person's session
    (then the stamp is delegated and names the person when the agent gave them). An edit makes a new version, which has no stamp until the step is done again; the
    system's done, and a step opened again, is no stamp. ``{"step", "by", "at", "storyVersion", "delegated", "agent", "instruction"}``."""
    key = review_step_key(rows)
    step = next((row for row in rows if row.get("stepKey") == key), None)
    if step is None or step.get("state") != STEP_DONE or step.get("storyVersion") != version_number:
        return None
    if step.get("actorKind") == ACTOR_PERSON:
        return {"step": key, "by": step.get("actorLabel") or step.get("actorSub"), "at": step.get("changedAt"), "storyVersion": version_number, "delegated": False}
    if step.get("actorKind") == ACTOR_AGENT:   # an agent in a person's session closes the review as that person may; the person and their words are named when it gave them
        return {"step": key, "by": step.get("onBehalfOf") or step.get("actorLabel") or step.get("actorSub"), "at": step.get("changedAt"), "storyVersion": version_number, "delegated": True,
                "agent": step.get("actorLabel"), "instruction": step.get("instruction")}
    return None


def lineage_review_stamp(client, lineage: str, version_number: int) -> dict[str, Any] | None:
    """``review_stamp`` of the lineage being published or announced (a translation's own ``{story}--{language}`` lineage): one index read by parent."""
    rows = read_steps(client, lineage)
    step = next((row for row in rows if row.get("stepKey") == review_step_key(rows)), None)
    recorded = step.get("storyVersion") if step else None
    if step is not None and step.get("state") == STEP_DONE and recorded is not None and int(recorded) < version_number:
        # A tweak keeps the review (Ryan, 2026-12-15), so its version carries the stamp of the version the review was done for; a rewrite since then does not.
        from .story_change_kind import rewrite_between
        from .story_reporting import story_versions

        if not rewrite_between({int(row.get("versionNumber") or 0): row for row in story_versions(client, lineage)}, int(recorded), version_number):
            return review_stamp(rows, int(recorded))
    return review_stamp(rows, version_number)


def open_required(rows: list[dict[str, Any]], procedure: Procedure = DEFAULT_PROCEDURE) -> list[dict[str, Any]]:
    required = set(required_keys(procedure))
    return [row for row in rows if row["stepKey"] in required and row.get("state") == OPEN]


def require_coverage_recorded(client, lineage: str) -> None:
    """A Story leaves the idea stage for a stage where its pitch is committed (reporting and later) only with the coverage step closed: done with a findings note,
    or skipped with a reason. Not a publish gate (the step is optional and a Story past the idea stage has no item for it). A Story with no open coverage item (no checklist
    yet, or a Story that never had the step) is not held. Raises ``ChecklistError`` naming the commands."""
    from .newsroom_process import COVERAGE_KEY

    row = next((row for row in read_steps(client, lineage) if row["stepKey"] == COVERAGE_KEY), None)
    if row is not None and row.get("state") == OPEN:
        raise ChecklistError(
            f"Check existing coverage (coverage) is open: before this Story leaves the idea stage, ask what the newsroom already covers with papyrus stories coverage --story {lineage}, "
            f"read the Stories it lists, then record what your evidence adds and update, follow-up or new story: papyrus stories steps complete {lineage} --step coverage --state done --note <findings> "
            "(or --state skipped --reason <why>). If the lookup fails with an error, the step cannot be completed from it: fix the error and run it again.",
            [{"key": COVERAGE_KEY, "label": "Check existing coverage"}])


def require_development_complete(client, lineage: str) -> None:
    """A Story enters the review stage only once every development step is closed (Ryan, 2026-12-14: "illustration and typesetting are both story development tasks that
    need to happen before a story is ready for review"). The development steps are the live, required steps of the procedure that sit at the reporting stage (research,
    outline, draft, copy edit and illustration in the default procedure; a step of the site's own at that stage counts too). Closed means done, skipped with a reason or
    not applicable. A Story with no checklist yet gets one first, so nothing slips through for want of a record. A translation has no board stage of its own and is not
    held. Raises ``ChecklistError`` naming each open step and the command that closes it."""
    from .content_item_lifecycle import DEVELOPMENT_STAGE
    from .item_language import localization_original
    from .story_reporting import current_story_version

    current = current_story_version(client, lineage)
    if localization_original(current, getattr(client, "tenant_id", None)) is not None:
        return
    procedure = procedure_of(client)
    rows = read_steps(client, lineage)
    if not rows:
        sync_checklist(client, lineage)
        rows = read_steps(client, lineage)
    development = {step.key: step for step in template_steps(procedure) if step.stage == DEVELOPMENT_STAGE and not step.optional}
    blocking = [row for row in rows if row["stepKey"] in development and row.get("state") == OPEN]
    if blocking:
        raise ChecklistError(
            "This Story is not ready for review: these development steps are open: "
            + "; ".join(f"{development[row['stepKey']].title} ({row['stepKey']})" for row in blocking)
            + f". Finish each, or mark it skipped with a reason or not applicable with a reason: papyrus stories steps complete {lineage} --step <step> --state <state> --reason <why>.",
            [{"key": row["stepKey"], "label": development[row["stepKey"]].title} for row in blocking],
        )


TWEAK, REWRITE_PUBLISH, NOT_PUBLIC = "tweak", "rewrite", "not-public"

#: Said in a refusal that names an open review: an agent in a signed-in session can record it, with no person standing by.
AGENT_CAN_RECORD_REVIEW = ("An agent in a signed-in session can record a review itself: papyrus stories steps complete {lineage} --step <review step> --state done "
                           "--note <what you found> (--on-instruction-of and --quote, a person's name and words, are optional records, never a condition).")


def live_version(client, lineage: str) -> dict[str, Any] | None:
    """The version of the lineage that is public now (the one its ``PublishedItem`` was made from), or None: never published, unpublished or retired."""
    from .publishing import published_item_id_for

    live = client.get_record("PublishedItem", published_item_id_for(lineage))
    if not live or not live.get("sourceItemId"):
        return None
    return client.get_record("Item", live["sourceItemId"])


def publication_kind(client, item: dict[str, Any], lineage: str) -> tuple[str, dict[str, Any] | None]:
    """How publishing ``item`` is judged (Ryan, 2026-12-15: "we should be able to make little tweaks to articles without redoing the whole entire checklist"):

    * ``tweak``: a Story that is public now, and no version since the live one was saved as a rewrite: judged only on what the tweak changed (``_require_tweak``);
    * ``rewrite``: a Story that is public now, and a version since the live one (this one included) was saved as a rewrite, so a chain of saves whose last one is a
      tweak is still a rewrite: the whole checklist;
    * ``not-public``: a first publication, or a Story that is unpublished or retired: the whole checklist.

    Returns the kind and the live version (None when not public). One index read of the lineage's versions, only when the Story is public."""
    from .story_change_kind import rewrite_between
    from .story_reporting import story_versions

    live = live_version(client, lineage)
    if live is None:
        return NOT_PUBLIC, None
    versions = {int(row.get("versionNumber") or 0): row for row in story_versions(client, lineage)}
    number = int(item.get("versionNumber") or 0)
    versions[number] = item
    return (REWRITE_PUBLISH if rewrite_between(versions, int(live.get("versionNumber") or 0), number) else TWEAK), live


def _tweak_problems(client, item: dict[str, Any], live: dict[str, Any], lineage: str, procedure: Procedure) -> list[tuple[str, str, str]]:
    """What a tweak of a public Story changed that a step must judge: ``(key, why, how to close it)`` for each. The cover is judged by the illustration step when the
    tweak changed a picture; a changed sentence that carries a citation, or a new or changed citation, is judged by the citation check. Nothing else is asked, not even a
    step that was never done or that the template gained later."""
    from .item_language import localization_original
    from .story_change_kind import text_and_picture_fingerprints

    problems: list[tuple[str, str, str]] = []
    rows = read_steps(client, lineage)
    if (ILLUSTRATION_KEY in procedure.by_key and localization_original(item, getattr(client, "tenant_id", None)) is None
            and text_and_picture_fingerprints(live)[1] != text_and_picture_fingerprints(item)[1]):
        why = illustration_problem(client, item, rows)
        if why:
            problems.append((ILLUSTRATION_KEY, why, illustration_resolution(lineage)))
    if FACT_CHECK_KEY in procedure.by_key and procedure.by_key[FACT_CHECK_KEY].status == LIVE:
        why = changed_citations_problem(item, live, rows)
        if why:
            problems.append((FACT_CHECK_KEY, why, citation_check_resolution(lineage)))
    return problems


def changed_citations_problem(item: dict[str, Any], live: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
    """Why the cited passages a tweak changed have no citation check, or None. A passage is changed when its words or its citations are not among the live version's,
    or a source it cites is at another address; it is checked when the recorded passing check answered exactly that passage (``claim_statuses``). A passage the tweak left
    alone keeps the answer it had, or none: a Story published before the check existed is not asked about the sentences it already had. A person's exception (skipped or
    not applicable, with its reason) stands."""
    from .story_citation_check import (CLAIM_CHECKED, cited_passages, claim_statuses, entries_with_inline_links, source_address,
                                       story_version_facts)

    step = next((row for row in rows if row["stepKey"] == FACT_CHECK_KEY), None)
    if step is not None and step.get("state") in (SKIPPED, NOT_APPLICABLE):
        return None
    metadata, entries, body, _ = story_version_facts(item)
    live_metadata, live_entries, live_body, _ = story_version_facts(live)
    live_passages = {(passage.text, passage.citation_keys) for passage in cited_passages(live_body)}
    live_sources = entries_with_inline_links(live_body, live_entries)
    sources = entries_with_inline_links(body, entries)
    status = {row["passage"]: row for row in claim_statuses(metadata, body)}
    unchecked = []
    for passage in cited_passages(body):
        moved = any(source_address(sources.get(key) or {}) != source_address(live_sources.get(key) or {}) for key in passage.citation_keys)
        if ((passage.text, passage.citation_keys) not in live_passages or moved) and status[passage.passage_id]["status"] != CLAIM_CHECKED:
            unchecked.append(f"\"{passage.text[:120]}\"")
    if not unchecked:
        return None
    return f"{len(unchecked)} cited passage(s) changed since the live version and have no citation check: " + "; ".join(unchecked[:5]) + ("; ..." if len(unchecked) > 5 else "")


def _require_tweak(client, item: dict[str, Any], live: dict[str, Any], lineage: str, procedure: Procedure) -> None:
    """The publish rule for a tweak of a public Story: only what the tweak changed is judged (``_tweak_problems``). Raises ``ChecklistError`` naming each."""
    from .item_language import localization_original

    translated = localization_original(item, getattr(client, "tenant_id", None)) is not None
    if translated:
        from .authored_editions import is_authored

        if not is_authored(item):
            _require_language_tweak(client, item, lineage, translation_procedure(procedure))
            return
    problems = _tweak_problems(client, item, live, lineage, procedure)
    if not problems:
        return
    titles = {key: procedure.by_key[key].title for key, _, _ in problems}
    raise ChecklistError(
        "Publishing is blocked: this revision is a tweak of the live Story, so only what it changed is judged, and these required steps are open: "
        + "; ".join(f"{titles[key]} ({key}): {why}" for key, why, _ in problems)
        + "".join(f" For {titles[key]}: {how}" for key, _, how in problems)
        + " Everything else keeps the answers it had. If the claims, the argument or the structure changed, save the revision again as a rewrite instead, and the whole checklist applies.",
        [{"key": key, "label": titles[key]} for key, _, _ in problems],
    )


def _require_language_tweak(client, item: dict[str, Any], lineage: str, procedure: Procedure) -> None:
    """A small correction to a live translation: its human review is not asked again, and nothing that was never done blocks. The measured checks that run by themselves
    when a version is saved (translate, faithfulness, copy edit: ``TRANSLATION_PROOF_KEYS``) still must not be open for this version."""
    rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    blocking = [key for key in TRANSLATION_PROOF_KEYS if key in procedure.by_key and (rows.get(key) or {}).get("state") == OPEN]
    if not blocking:
        return
    language = item.get("language") or "language"
    raise ChecklistError(
        f"Publishing is blocked: this correction to the live {language} translation is a tweak, so its human review is not asked again, but these checks measured when the version was saved are open: "
        + "; ".join(f"{procedure.by_key[key].title} ({key})" for key in blocking)
        + f". Fix the finding and save the version again, or record the step skipped with the reason: papyrus stories steps complete {lineage} --step <step> --state skipped --reason <why>.",
        [{"key": key, "label": procedure.by_key[key].title} for key in blocking],
    )


def require_checklist_closed(client, item: dict[str, Any]) -> list[dict[str, str]]:
    """The publish rule: a Story publishes only when every required step is done, skipped with a reason or not applicable with a reason.

    A Story that has no checklist yet (made before this existed) gets one first, marked done where evidence exists, so nothing slips through
    for want of a record. Raises ``ChecklistError`` naming each open step and the command that closes it.

    A tweak of a Story that is public now (``publication_kind``) is judged only on what it changed: its cover when a picture changed, the citation check for a changed
    cited sentence or citation. Steps about text readers already have, steps never done and steps the template gained later do not block it (Ryan, 2026-12-15: "we should
    be able to make little tweaks to articles without redoing the whole entire checklist"). A first publication, a rewrite (a version since the live one saved as a rewrite)
    and a Story that is not public meet the whole checklist."""
    from .authored_editions import is_authored
    from .content_item_lifecycle import is_story_item_type
    from .item_language import localization_original

    if not is_story_item_type(item.get("type")):
        return []
    lineage = item.get("lineageId") or item["id"]
    procedure = procedure_of(client)   # a procedure that cannot be read stops the publish: nothing guesses which one the site has
    kind, live = publication_kind(client, item, lineage)
    if kind == TWEAK:
        _require_tweak(client, item, live, lineage, procedure)
        return []
    if localization_original(item, getattr(client, "tenant_id", None)) is not None and not is_authored(item):
        _require_language_checklist_closed(client, item, lineage, translation_procedure(procedure))
        return []
    rows = read_steps(client, lineage)
    if not rows or any(step.key not in {row["stepKey"] for row in rows} for step in template_steps(procedure) if step.key != PUBLISH_KEY):
        # A template step this version has no item for (the template gained it after the Story was first published, or the item was never written) is created now and judged
        # like any other: a missing item never reads as closed. A revision of a published Story is not a record of what happened, so it gets the step too.
        sync_checklist(client, lineage, as_record=False)
        rows = read_steps(client, lineage)
    titles = {key: step.title for key, step in {**STEP_BY_KEY, **procedure.by_key}.items()}
    blocking = [row for row in open_required(rows, procedure) if row["stepKey"] not in (FACT_CHECK_KEY, ILLUSTRATION_KEY, RATED_KEY, RELATED_KEY)]
    lines = [f"{titles[row['stepKey']]} ({row['stepKey']})" for row in blocking]
    open_steps = [{"key": row["stepKey"], "label": titles[row["stepKey"]]} for row in blocking]
    unchecked = fact_check_problem(item, rows) if FACT_CHECK_KEY in procedure.by_key and procedure.by_key[FACT_CHECK_KEY].status == LIVE else None
    if unchecked:
        lines.insert(0, f"{titles[FACT_CHECK_KEY]} ({FACT_CHECK_KEY}): {unchecked}")
        open_steps.insert(0, {"key": FACT_CHECK_KEY, "label": titles[FACT_CHECK_KEY]})
    problem = illustration_problem(client, item, rows) if ILLUSTRATION_KEY in procedure.by_key else None
    if problem:
        lines.append(f"{titles[ILLUSTRATION_KEY]} ({ILLUSTRATION_KEY}): {problem}")
        open_steps.append({"key": ILLUSTRATION_KEY, "label": titles[ILLUSTRATION_KEY]})
    unrated = rated_problem(client, item) if RATED_KEY in procedure.by_key else None
    if unrated:
        lines.append(f"{titles[RATED_KEY]} ({RATED_KEY}): {unrated}")
        open_steps.append({"key": RATED_KEY, "label": titles[RATED_KEY]})
    unrelated = related_problem(client, item, rows, procedure) if RELATED_KEY in procedure.by_key else None
    if unrelated:
        lines.append(f"{titles[RELATED_KEY]} ({RELATED_KEY}): {unrelated}")
        open_steps.append({"key": RELATED_KEY, "label": titles[RELATED_KEY]})
    if lines:
        raise ChecklistError(
            "Publishing is blocked: these required steps are open: " + "; ".join(lines) + ". Mark each done, skipped with a reason or "
            f"not applicable with a reason: papyrus stories steps complete {lineage} --step <step> --state <state> --reason <why>. {AGENT_CAN_RECORD_REVIEW.format(lineage=lineage)}"
            + (f" For Fact-check: {citation_check_resolution(lineage)}" if unchecked else "")
            + (f" For Illustration: {illustration_resolution(lineage)}" if problem else "")
            + (f" For Rated: {rated_resolution(lineage)}" if unrated else "")
            + (f" For Related content: {related_resolution(lineage)}" if unrelated else ""),
            open_steps,
        )
    return [{"key": row["stepKey"], "label": titles.get(row["stepKey"], row["stepKey"]), "reason": str(row.get("reason") or "")}
            for row in rows if row["stepKey"] == RELATED_KEY and row.get("state") == SKIPPED]


def _require_language_checklist_closed(client, item: dict[str, Any], lineage: str, procedure: Procedure) -> None:
    """The publish rule for a translation: the checklist of its own lineage, read at the version being published. A required step that is open, or has no row
    (a translation saved before language checklists), blocks; so does a ``human_review`` done for an earlier version, because an edit drops the review.
    Rating and the cover are the original's and are not asked here."""
    from .story_change_kind import rewrite_between
    from .story_reporting import story_versions

    rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    version = int(item.get("versionNumber") or 0)
    by_number = {int(row.get("versionNumber") or 0): row for row in story_versions(client, lineage)} if any(
        row.get("state") == STEP_DONE and procedure.by_key.get(row["stepKey"]) is not None and procedure.by_key[row["stepKey"]].versioned
        and int(row.get("storyVersion") or 0) != version for row in rows.values()) else {}
    by_number[version] = item
    blocking: list[tuple[str, str]] = []
    for key in required_keys(procedure):
        row = rows.get(key)
        if row is None or row.get("state") == OPEN:
            blocking.append((key, ""))
        elif (procedure.by_key[key].versioned and row.get("state") == STEP_DONE and int(row.get("storyVersion") or 0) != version
              and rewrite_between(by_number, int(row.get("storyVersion") or 0) or None, version)):
            # A review is dropped by a rewrite, never by a tweak (a small correction keeps it): only a rewrite since the version it was done for holds it.
            blocking.append((key, f" (done for version {row.get('storyVersion')}, this is version {version}, and a rewrite came between)"))
    if not blocking:
        return
    language = item.get("language") or "language"
    raise ChecklistError(
        f"Publishing is blocked: these required steps of the {language} translation are open: "
        + "; ".join(f"{procedure.by_key[key].title} ({key}){why}" for key, why in blocking)
        + f". Mark each done, skipped with a reason or not applicable with a reason: papyrus stories steps complete {lineage} --step <step> --state <state> --reason <why>"
        + " (a review needs --note with the findings instead). " + AGENT_CAN_RECORD_REVIEW.format(lineage=lineage),
        [{"key": key, "label": procedure.by_key[key].title} for key, _ in blocking],
    )


def record_translation_steps(client, record: dict[str, Any], checklist: dict[str, Any], *, now: str | None = None) -> None:
    """Writes a translation's rows when a version of it is saved: ``record`` is the saved ``Item`` version and ``checklist`` its provenance's ``checklist``
    (what the run, the import or the correction proved). Translate, faithfulness and copy edit are recorded for this version, done where the provenance
    says so and open where it does not; human review and publishing are created open and never touched here, so a review a person recorded earlier is
    judged against the new version by the gate and a published row stays published."""
    now = now or utc_now()
    lineage = record["lineageId"]
    version = int(record["versionNumber"])
    procedure = translation_procedure(procedure_of(client))
    rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    record_manual_flag_on_steps_that_lack_it(client, lineage, rows, procedure)
    reopen_after_text_edit(client, lineage, rows, procedure, version, now=now, story=record, done_too=False)   # the gate holds a translation's review to its version
    for step in procedure.steps:
        existing = rows.get(step.key)
        if step.key in TRANSLATION_PROOF_KEYS:
            proof = checklist.get(step.key) or {}
            done = bool(proof.get("done"))
            if existing and existing.get("state") == (STEP_DONE if done else OPEN) and existing.get("storyVersion") == version:
                continue
            row = _apply(existing or _new_row(lineage, step.key, procedure), STEP_DONE if done else OPEN, TRANSLATION_RUN_ACTOR if done else TEMPLATE_ACTOR, now,
                         evidence=proof.get("proof") if done else None,
                         note=None if done else "A finding at error severity is left in the text: fix it and import the copy again, or record this step skipped with the reason.", story_version=version)
        elif existing is None:
            row = _apply(_new_row(lineage, step.key, procedure), OPEN, TEMPLATE_ACTOR, now, story_version=version)
        else:
            continue
        _write(client, row)


def illustration_problem(client, item: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
    """Why the version being published still has an unresolved Illustration, or None. Read from the records of that version, not from the stored item alone:
    an exception (skipped or not applicable, with its reason) stands; otherwise the cover must be proved for this very version, so a step recorded done
    before the cover was removed does not pass. A Story published before the step existed has no item and is judged the same way, so its revision must close it."""
    from .story_illustration import DONE as COVER_DONE, NOT_APPLICABLE as COVER_NOT_REQUIRED, cover_evidence, inputs_for_item

    step = next((row for row in rows if row["stepKey"] == ILLUSTRATION_KEY), None)
    if step is not None and step.get("state") in (SKIPPED, NOT_APPLICABLE):
        return None
    found, text = cover_evidence(inputs_for_item(client, item, _metadata_of(item)))
    if found in (COVER_DONE, COVER_NOT_REQUIRED):
        return None
    return text


def citation_check_resolution(lineage: str) -> str:
    from .story_citation_check import resolution

    return resolution(lineage)


def fact_check_problem(item: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
    """Why the version being published has no passing citation check, or None. Read from that very version's metadata and text, never from the stored item
    alone: a check recorded before the text changed does not pass. A person's exception (skipped or not applicable, with its reason) stands. A Story published
    before the step existed has no item and is judged the same way, so its revision must be checked."""
    from .story_citation_check import DONE as CHECKED, citation_check_evidence

    step = next((row for row in rows if row["stepKey"] == FACT_CHECK_KEY), None)
    if step is not None and step.get("state") in (SKIPPED, NOT_APPLICABLE):
        return None
    found, text = citation_check_evidence(_metadata_of(item), item.get("bodyMarkus") or "")
    return None if found == CHECKED else text


def rated_problem(client, item: dict[str, Any]) -> str | None:
    """Why the version being published is not rated where the site requires it, or None. Read from the rating on that very version, never from a stored
    answer: a rating is carried onto every new version of a Story, so a republish of a rated Story passes, and clearing the rating makes the next publish
    refuse. There is no exception to record. A Story already published stays published whatever its rating; only a publish or republish is gated."""
    from .story_rating import DONE as RATED_DONE, NOT_APPLICABLE as RATED_NOT_REQUIRED, inputs_for_item, rating_evidence

    found, text = rating_evidence(inputs_for_item(client, item))
    return None if found in (RATED_DONE, RATED_NOT_REQUIRED) else text


def related_problem(client, item: dict[str, Any], rows: list[dict[str, Any]], procedure: Procedure) -> str | None:
    """Why the Story being published has no related content, or None. A required step is read from the Story's links now, never from a stored answer: a link taken back after
    the step closed does not pass, and a link made after the last sync does. A person's or agent's skip with a reason stands; the publish answer shows it."""
    from .story_related_content import DONE as RELATED_DONE, current_inputs, related_evidence

    if procedure.by_key[RELATED_KEY].optional or procedure.by_key[RELATED_KEY].status != LIVE:
        return None
    step = next((row for row in rows if row["stepKey"] == RELATED_KEY), None)
    if step is not None and step.get("state") in (SKIPPED, NOT_APPLICABLE):
        return None
    found, text = related_evidence(current_inputs(client, item.get("lineageId") or item["id"], item))
    return None if found == RELATED_DONE else text


def mark_published(client, lineage: str, *, actor_label: str) -> None:
    """After a publish succeeds, the publish step is done. Best effort: the page is live whatever happens here."""
    try:
        existing = {row["stepKey"]: row for row in read_steps(client, lineage)}
        row = existing.get(PUBLISH_KEY)
        if row is not None and row.get("state") != STEP_DONE:
            set_step(client, lineage, PUBLISH_KEY, STEP_DONE, actor={"kind": ACTOR_PERSON, "label": actor_label}, evidence="Story is published")
    except Exception as error:  # noqa: BLE001
        print(f"checklist\tnot updated\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)


def steps_for_display(rows: list[dict[str, Any]], lineage: str, procedure: Procedure = DEFAULT_PROCEDURE, current_version: int | None = None) -> list[dict[str, Any]]:
    """Each stored step with its title and the command that moves it on, for ``stories procedure show`` and for a panel. ``carriedSkip`` is how a skip made on an
    earlier version than ``current_version`` reads (``skip_label``)."""
    shown = []
    for row in rows:
        step = procedure.by_key.get(row["stepKey"])
        if step is None:
            continue
        shown.append({**row, "title": step.title, "role": step.role, "command": step.command.replace("{story}", lineage), "carriedSkip": skip_label(row, current_version)})
    return shown


def backfill(client, *, apply: bool, stages: tuple[str, ...] | None = None, page_size: int = 50, report=None, only_record_the_note_rule: bool = False) -> dict[str, int]:
    """The one-time sweep: a checklist for every existing Story, published ones included, paged by stage.

    Steps are marked done where evidence exists (the same logic as a live write) and left open otherwise. A Story that already has a full
    checklist is counted and not touched. With ``apply`` False nothing is written and the counts say what would be.

    With ``only_record_the_note_rule`` the sweep creates no step and closes none: it records, on the steps a Story already has, whether marking them done
    needs a note, in place, and leaves the Story's own row and its progress as they are."""
    from .content_item_lifecycle import CONTENT_ITEM_STAGES, is_story_item_type

    counts = {"stories": 0, "already_complete": 0, "created_items": 0, "done_by_evidence": 0, "failed": 0, "note_rule_recorded_on_items": 0}
    seen: set[str] = set()
    for stage in stages or CONTENT_ITEM_STAGES:
        for row in client.iterate_newest_first("itemsByStage", stage, page_size=page_size):
            lineage = row.get("lineageId") or row["id"]
            if lineage in seen or not is_story_item_type(row.get("type")):
                continue
            seen.add(lineage)
            counts["stories"] += 1
            try:
                outcome = _backfill_one(client, lineage, apply=apply, only_record_the_note_rule=only_record_the_note_rule)
            except Exception as error:  # noqa: BLE001 - one bad Story never stops the sweep
                counts["failed"] += 1
                print(f"stories\tchecklist-backfill\tfailed\t{lineage}\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)
                continue
            if outcome is None or not (outcome["created"] or outcome["completed"]):
                counts["already_complete"] += 1
            if outcome is not None:
                counts["created_items"] += len(outcome["created"])
                counts["done_by_evidence"] += len(outcome["completed"])
                counts["note_rule_recorded_on_items"] += len(outcome.get("manualFlagRecorded") or [])
            if report:
                report(lineage, outcome)
    return counts


def _backfill_one(client, lineage: str, *, apply: bool, only_record_the_note_rule: bool = False) -> dict[str, Any] | None:
    rows = {row["stepKey"]: row for row in read_steps(client, lineage)}
    facts = story_facts(client, lineage)
    procedure = Procedure.from_spec(facts.get("procedureSpec"))
    assessment = assess(facts)
    states = {row["key"]: row["state"] for row in assessment["steps"]}
    # A published Story's checklist is a record: it gets its whole checklist once, never a later template step (see sync_checklist).
    missing = [] if (rows and facts["stage"] == "published") else [
        step.key for step in template_steps(procedure) if step.key not in rows and states.get(step.key) != EVIDENCE_NOT_APPLICABLE
        and not (facts["stage"] == "published" and step.key in ADDED_AFTER_PUBLISH_KEYS and states.get(step.key) != DONE)
    ]
    completable = [key for key, row in rows.items() if row["state"] == OPEN and states.get(key) == DONE and not _reopened_by_person(row)]
    procedure_of_these_steps = translation_procedure(procedure_of(client)) if facts.get("localizationOf") else procedure
    manual_flag_recorded = record_manual_flag_on_steps_that_lack_it(client, lineage, rows, procedure_of_these_steps, apply=apply)
    if only_record_the_note_rule or (not missing and not completable):
        return {"created": [], "completed": [], "manualFlagRecorded": manual_flag_recorded} if manual_flag_recorded else None
    if apply:
        return {**sync_checklist(client, lineage, facts=facts, assessment=assessment), "manualFlagRecorded": manual_flag_recorded}
    return {"created": missing, "completed": [key for key in [*missing, *completable] if states.get(key) == DONE], "manualFlagRecorded": manual_flag_recorded}


def checklist_lines(shown: list[dict[str, Any]], stale: int = 0) -> list[str]:
    """The stored checklist as tab-separated lines for ``papyrus stories procedure show``: an ``item`` line each, then the progress."""
    if not shown:
        return ["\t".join(["checklist", "none", "no checklist yet; a write to the Story makes one"])]
    lines = []
    for row in shown:
        who = f"{row.get('actorKind')}:{row.get('actorLabel')}" if row.get("actorKind") else ""
        if row.get("onBehalfOf"):
            who += f" on the instruction of {row['onBehalfOf']}: \"{row.get('instruction') or ''}\""
        detail = row.get("carriedSkip") or row.get("reason") or row.get("note") or row.get("evidence") or ""
        lines.append("\t".join(["item", row["stepKey"], row["state"], row["title"], who, str(row.get("changedAt") or ""), detail]))
        for note in row.get("notes") or []:
            lines.append("\t".join(["note", row["stepKey"], f"{note.get('actorKind')}:{note.get('actorLabel') or note.get('actorSub')}", str(note.get("at") or ""), str(note.get("text") or "").replace("\n", " ")]))
    lines.append("\t".join(["checklist", "progress", progress_text(summary_of(shown), stale)]))
    return lines
