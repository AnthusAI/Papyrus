"""The one definition of how a Story moves through the newsroom (docs/story-procedure.md).

Pure data and pure functions, no model calls. The CLI reads it for `papyrus stories procedure show` and for the reminders printed after a write.
Each live step is also an item of the Story's stored checklist (story_checklist.py): a skipped step needs a recorded reason, and publishing
refuses while a required step is open. The four review steps are the template's readers' lenses. Human sign-off is never a stage: a person
comes in through a review request."""

from __future__ import annotations

import dataclasses
import json
import re
import sys
from dataclasses import dataclass
from typing import Any, Callable

from .content_item_lifecycle import CONTENT_ITEM_STAGES
from .finding_dismissals import describe_open_findings, open_findings

LIVE = "live"
OFF = "off"
NOT_BUILT = "not_built"

DONE = "done"
NOT_DONE = "not_done"
UNKNOWN = "unknown"
SKIPPED = "skipped"
NOT_APPLICABLE = "not_applicable"
#: Versioned steps whose answer is the Story's pictures, not its words: an unchanged text carries a done review over, but never a done cover (a cover taken off in a
#: later version leaves the step stale).
PICTURE_STEPS = frozenset({"illustration"})
#: Recorded done, but against an earlier version of the Story than the current one (only versioned steps).
STALE = "stale"
CLOSED_STATES = (DONE, SKIPPED, NOT_APPLICABLE)

COVERAGE_KEY = "coverage"
#: The stages a Story moves to when its pitch is committed: leaving the idea stage for one of these needs the coverage step closed (story_checklist.require_coverage_recorded).
PITCH_COMMITTED_STAGES = ("reporting", "review")
OUTLINE_KEY = "outline"
EDITOR_REVIEW_KEY = "editorReview"
STAGES_WITH_A_DRAFT = ("review", "published")
#: Stages before any cover or rating can exist: the cover and rating evidence is read only from reporting on, where illustration is a development step.
EARLY_STAGES = ("idea",)
STAGES_WITHOUT_NEXT_STEP = ("spiked", "held", "published")

#: Steps added after Stories were already published. A published Story that has no item for one is a record of what happened before the step existed, so it is
#: never listed as remaining; a revision of it (not published as such) gets the step like any draft.
ADDED_AFTER_PUBLISH_KEYS = ("fact_check", "illustration", "rated")

#: The version of this template. Raise it whenever a step is added, removed or changes its status, so each checklist item records the template it came from.
TEMPLATE_VERSION = 10


@dataclass(frozen=True)
class Step:
    key: str
    stage: str
    role: str
    title: str
    command: str
    status: str
    optional: bool
    note: str
    #: Done by hand: no record proves it, so marking it done needs a short findings note (the four review lenses).
    manual: bool = False
    #: Depends on the Story's text, so a done record is only good for the version it was recorded against: a newer version makes it stale.
    versioned: bool = False


STEPS: tuple[Step, ...] = (
    Step("coverage", "idea", "Editor agent, reporter or a person", "Check existing coverage",
         "papyrus stories coverage --story {story}", LIVE, True,
         "Before the pitch or the research is committed, run the lookup on the lead (papyrus stories coverage: its text, --reference, --url or --story) and read the Stories it lists. Then mark this step done with a "
         "findings note: what the new evidence adds, and one recommendation, update, follow-up or new story "
         "(papyrus stories steps complete {story} --step coverage --state done --note <findings>), or skipped with a reason. If the lookup fails with an error, the step cannot be completed from it: fix the error and run it again. Only a Story at the idea stage has this step, and it cannot leave the idea stage until the step is closed; it never blocks publishing.", True),
    Step("choose", "idea", "Editor agent or a person", "Choose the idea", "papyrus ideas choose-for-sections --section <section>", LIVE, False,
         "The editor agent picks few, under a rate limit. A person can pick by hand with stories assign-research, or undo a pick by moving the Story back."),
    Step("direction", "idea", "An editor, or an agent in an editor's session", "Give the research direction",
         "papyrus stories assign-research {story} --body-file direction.md", LIVE, False,
         "The direction is the Assignment's instructions. An editor's sign-in is enough, on the command line and on the hosted tools: assign-research opens the assignment "
         "(an idea needs its coverage check recorded first) and moves an idea to reporting."),
    Step("research", "reporting", "A reporter, or an editor's session", "Research the Story",
         "papyrus assignments apply-research-packet <assignment id> --body-file packet.json", LIVE, False,
         "The research packet is stored on the Assignment. An editor's sign-in is enough, on the command line and on the hosted tools: apply-research-packet puts a finished "
         "packet on the Assignment's Story. The multi-search run (papyrus assignments research-multi) makes one with AWS credentials."),
    Step("outline", "reporting", "Editor agent, or an editor's session", "Write the outline after the research",
         "papyrus stories save-revision {story} --version-id <version-id> --reason Outline --outline", LIVE, False,
         "Done when a saved version is marked as the outline: papyrus stories save-revision {story} --version-id <version-id> --reason Outline --outline saves the outline and marks it in one call "
         "(an editor, or an agent in an editor's session); a plain save-revision does not mark it. A later version counts as the draft."),
    Step("draft", "reporting", "Copywriter", "Write the draft",
         "papyrus stories write-draft --story {story}", LIVE, False,
         "A version newer than the outline, saved with papyrus stories save-revision (a save with --outline is the outline, not the draft). Share a review link: after each save, show the editor the Story's console link, which opens its current version (the story console row of stories save-revision, or papyrus links --story LINEAGE on the command line), before asking for anything."),
    Step("copy_edit", "reporting", "Copywriter with Humanus", "Copy-edit the draft",
         "papyrus guidelines versions check --item <current version id>", LIVE, False,
         "A finished editorial check of the current version with no error-level violation. Share a review link: show the editor the Story's console link, which opens its current version, before asking to publish.",
         versioned=True),
    Step("illustration", "reporting", "Editor, or an agent following the figures skill", "Illustrate",
         "papyrus stories save-revision-from-files {story} --version-id <version-id> --body-file draft.md --images ./pictures", LIVE, False,
         "Required for the Story types the site lists in its design-system setting illustrationRequiredTypes (articles by default). Done only when the records prove it: the current version has a cover "
         "(front matter image) that is a stored asset (no approval is required; an approval is recorded as metadata in the front matter coverImage record, never as a credit line; papyrus skills show figures and papyrus guide add-a-picture), "
         "with its dark picture where the site requires dark figures. Before drawing a figure, read the figures skill with the site's "
         "design system: papyrus skills show figures --with-design-system. It cannot be marked done by hand. A person can record an exception instead: "
         "papyrus stories steps complete {story} --step illustration --state skipped --reason <why>.", versioned=True),
    Step("typesetting", "reporting", "Editor", "Typeset", "", NOT_BUILT, True, "Not built yet."),
    Step("fact_check", "review", "Fact-check agent", "Fact-check the draft",
         "papyrus stories citations worklist {story}", LIVE, False,
         "Every citation, by an agent following the citation-check skill (papyrus skills show citation-check), proved by code: confirm each cited source exists, quote the line in it that "
         "supports each passage citing it, and replace a blog or news write-up with the most primary source there is (official transcript, government record, "
         "original paper, the organization's own report). A claim no source supports is fixed or cut. `papyrus stories citations worklist {story}` returns the "
         "worklist; `papyrus stories citations record {story}` (the filled-in answers are its body) checks them against the text and the sources and closes the step only when every one holds. It cannot be "
         "marked done by hand; a person can record an exception with a reason.",
         versioned=True),
    Step("editor_review", "review", "Editor agent", "Editor review", "", OFF, False,
         "Off: needs the editor_review.tac procedure, which no site has on."),
    Step("review_people", "review", "An editor, or an agent in an editor's session", "Reviewed for readers",
         "papyrus stories steps complete {story} --step review_people --state done --note <findings>", LIVE, False,
         "Human readers: a person reads the Story as a reader would and records the findings; this is the Story's human review stamp. An agent in a signed-in session records it "
         "as that session's editor may; --on-instruction-of and --quote name the person and their words when it has them, and are optional. What each lens checks is a later design (PPY-59c772df).", True, versioned=True),
    Step("review_reader_agents", "review", "Editor or reviewing agent", "Reviewed for AI reader agents",
         "papyrus stories steps complete {story} --step review_reader_agents --state done --note <findings>", LIVE, False,
         "AI agents that read the page for a person. Findings are recorded by hand for now (PPY-59c772df).", True, versioned=True),
    Step("review_search", "review", "Editor or reviewing agent", "Reviewed for search",
         "papyrus stories steps complete {story} --step review_search --state done --note <findings>", LIVE, False,
         "Search crawlers. Findings are recorded by hand for now (PPY-59c772df).", True, versioned=True),
    Step("review_social", "review", "Editor or reviewing agent", "Reviewed for social previews",
         "papyrus stories steps complete {story} --step review_social --state done --note <findings>", LIVE, False,
         "Social previews (link cards). Run `papyrus stories check-lenses {story} --lens social` (the site's settings are read from web/projection.json in the checkout, or the directory in PAPYRUS_SITE_STATIC_DIR, or the copy the hosted tool has): it fetches the planned og:image (absolute HTTPS, status, Content-Type, format, size, shape). "
         "A WebP or AVIF, a small or oddly shaped picture, a missing, invalid or unreachable one is a warning or not verified, never a pass; make a JPEG or PNG share rendition and keep the modern format for the page. "
         "Also read title, description and picture together for relevance, legibility, alt text and misleading context. The findings note records the tested URL, format, dimensions and result, and any platform uncertainty "
         "(no result is proof a platform shows the card). After publishing, fetch the live page and check its og:image and twitter:image and the public picture; report CDN or platform cache staleness separately.", True, versioned=True),
    Step("concepts", "review", "Editor or reviewing agent", "Associate with relevant Concepts",
         "papyrus stories concepts link {story} --concept \"Name\" --note <why>", LIVE, False,
         "Tag the Story with the accepted Concepts it is about (stories concepts link: exact names). Make a missing one with `papyrus knowledge concepts create --name NAME`; tagging a Concept that has no page publishes its page, "
         "unless an editor set it to have none. The step is done only when at least one tag shows on the live page (the Concept is accepted and its page is published); it names the tags that will not show and the command that fixes each. "
         "Then mark this step done with a findings note that names the Concepts added and any considered and left out "
         "(papyrus stories steps complete {story} --step concepts --state done --note <findings>), or skipped with a reason.", True),
    Step("related_content", "review", "Editor or reviewing agent", "Add related associations",
         "papyrus stories links suggest {story}", LIVE, False,
         "Measured, not marked: done when the records show at least one linked Story (article or post) and at least one linked Reference (any role), unless `papyrus stories links suggest` has no candidate of that kind, "
         "which meets that kind by itself. \"At least one\" is the floor, not a target. The suggestions are computed once when the draft exists and stored on the Story, and References that match well are linked for you "
         "(role see_also; unlink one that does not belong). A link to a Story always does both: work a natural inline hyperlink to the other Story into the body copy, built from its public address "
         "(the id address on id-address sites, never a slug), saved as a new draft version, and store the relation with `papyrus stories related link <lineage> --to <lineage>`; add a Reference with "
         "`papyrus stories references link <lineage> --reference <id> --role see_also`. The step's state says what is missing and the exact command. It cannot be marked done by hand; "
         "a person or agent can record an exception: `papyrus stories steps complete {story} --step related_content --state skipped --reason <why>`. The reason is kept and shown in the status and when the Story publishes."),
    Step("rated", "review", "An editor", "Rate the Story",
         "papyrus stories set-rating {story} --version-id <version-id> --revision <revision> --stars <1-5>", LIVE, False,
         "Required only for a site that turns on the design-system setting publishRequiresRating (off by default; a site without it has no item for this step). Done only when the records prove it: "
         "the Story has an editor's star rating of 1 to 5 recorded by a person (a rating of 0 or a model's prediction does not count). It cannot be marked done, skipped or not applicable by hand; "
         "an editor rates the Story with papyrus stories set-rating."),
    Step("publish", "published", "An editor, or an agent in an editor's session", "Publish the Story", "papyrus stories publish {story} --version-id <version-id>", LIVE, False,
         "The only hard gate. A signed-in editor's publish, a person's or their agent's, is the site's approval: where the site requires approval, an editor in a signed-in session publishes "
         "directly, and a run with no session files a review request for one."),
)


STEP_BY_KEY = {step.key: step for step in STEPS}
REVIEW_STEP_KEYS = tuple(step.key for step in STEPS if step.key.startswith("review_"))


@dataclass(frozen=True)
class Procedure:
    """The ordered steps of a Story's procedure: the engine's default (``STEPS``) or the site's own (``procedure_from_document``)."""

    steps: tuple[Step, ...]
    source: str = "default"   # "default" or "site"
    version: int | None = None   # the site document's catalog version
    #: Whether a translation needs a person's review before it publishes: True or False as the site's document says (``translationHumanReview``), or None
    #: to follow the review of readers (``review_people``) of an original. A site with nobody to read a language sets False and relies on the run's checks.
    translation_human_review: bool | None = None
    #: The match score from which a suggested Reference is linked by itself (``autoLinkReferenceScore`` of the site's document), ``False`` to link none, or None for the default
    #: (story_related_content.DEFAULT_AUTO_LINK_SCORE).
    auto_link_reference_score: float | bool | None = None

    @property
    def by_key(self) -> dict[str, Step]:
        return {step.key: step for step in self.steps}

    def spec(self) -> dict[str, Any] | None:
        """Plain data, so the facts of a Story stay JSON: None for the default."""
        return None if self.source == "default" else {"source": self.source, "version": self.version, "steps": [dataclasses.asdict(step) for step in self.steps],
                                                       "autoLinkReferenceScore": self.auto_link_reference_score}

    @staticmethod
    def from_spec(spec: dict[str, Any] | None) -> "Procedure":
        if not spec:
            return DEFAULT_PROCEDURE
        return Procedure(tuple(Step(**row) for row in spec["steps"]), spec.get("source", "site"), spec.get("version"), auto_link_reference_score=spec.get("autoLinkReferenceScore"))


DEFAULT_PROCEDURE = Procedure(STEPS)
BUILT_IN_OVERRIDES = ("title", "role", "command", "note", "optional")
CUSTOM_FIELDS = ("key", "stage", "role", "title", "command", "note", "optional", "versioned")
PUBLISH_STEP_KEY = "publish"


#: The procedure document's switch for a translation's review by a person (``Procedure.translation_human_review``).
TRANSLATION_HUMAN_REVIEW_FIELD = "translationHumanReview"
#: The procedure document's threshold for linking a suggested Reference by itself (``Procedure.auto_link_reference_score``): a number above zero, or false for none.
AUTO_LINK_FIELD = "autoLinkReferenceScore"


def auto_link_problem(value: Any) -> str | None:
    if value is False or (isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0):
        return None
    return "must be a number above zero (the match score from which a Reference is linked by itself) or false"


def procedure_problems(document: Any) -> list[tuple[str, str]]:
    """(field path, message) for each problem with a site procedure document's ``steps``. Empty means it can be used."""
    if not isinstance(document, dict) or not isinstance(document.get("steps"), list) or not document["steps"]:
        return [("steps", "must be a non-empty list of steps")]
    problems, seen = [], set()
    if TRANSLATION_HUMAN_REVIEW_FIELD in document and not isinstance(document[TRANSLATION_HUMAN_REVIEW_FIELD], bool):
        problems.append((TRANSLATION_HUMAN_REVIEW_FIELD, "must be true or false"))
    if AUTO_LINK_FIELD in document and (message := auto_link_problem(document[AUTO_LINK_FIELD])):
        problems.append((AUTO_LINK_FIELD, message))
    for index, entry in enumerate(document["steps"]):
        where = f"steps[{index}]"
        key = entry.get("key") if isinstance(entry, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", key):
            problems.append((where, "needs a key of lowercase letters, digits and underscores"))
            continue
        if key in seen:
            problems.append((where, f"the step {key!r} appears twice"))
        seen.add(key)
        built_in = STEP_BY_KEY.get(key)
        allowed = BUILT_IN_OVERRIDES if built_in else CUSTOM_FIELDS
        for field in entry:
            if field != "key" and field not in allowed:
                problems.append((f"{where}.{field}", "cannot be changed on a built-in step" if built_in else "is not a field of a step"))
        for field in ("title", "role", "command", "note"):
            if field in entry and (not isinstance(entry[field], str) or not entry[field].strip()):
                problems.append((f"{where}.{field}", "must be text"))
        for field in ("optional", "versioned"):
            if field in entry and not isinstance(entry[field], bool):
                problems.append((f"{where}.{field}", "must be true or false"))
        if not built_in:
            if not isinstance(entry.get("title"), str) or not entry["title"].strip():
                problems.append((f"{where}.title", "a step of your own needs a title"))
            if entry.get("stage") not in CONTENT_ITEM_STAGES:
                problems.append((f"{where}.stage", f"a step of your own needs a stage, one of {', '.join(CONTENT_ITEM_STAGES)}"))
    if not problems and document["steps"][-1]["key"] != PUBLISH_STEP_KEY:
        problems.append(("steps", "must end with the publish step, the only hard gate"))
    return problems


def procedure_from_document(document: dict[str, Any], version: int | None = None) -> Procedure:
    """The site's procedure: its listed steps in its order. A built-in step keeps its status and its checks (only its words and whether it is optional can
    change); a step of the site's own is done by hand with a findings note, like a review step. A built-in step left out is not part of the site's procedure."""
    problems = procedure_problems(document)
    if problems:
        raise ValueError("The procedure document has problems: " + "; ".join(f"{path} {message}" for path, message in problems))
    steps = []
    for entry in document["steps"]:
        built_in = STEP_BY_KEY.get(entry["key"])
        if built_in:
            steps.append(dataclasses.replace(built_in, **{field: entry[field] for field in BUILT_IN_OVERRIDES if field in entry}))
        else:
            steps.append(Step(entry["key"], entry["stage"], entry.get("role", "Editor or reviewing agent"), entry["title"], entry.get("command", ""), LIVE, bool(entry.get("optional", False)),
                              entry.get("note", ""), manual=True, versioned=bool(entry.get("versioned", False))))
    return Procedure(tuple(steps), "site", version, translation_human_review=document.get(TRANSLATION_HUMAN_REVIEW_FIELD),
                     auto_link_reference_score=document.get(AUTO_LINK_FIELD))


def procedure_of(client) -> Procedure:
    """The Story procedure of the site ``client`` is signed in to: its saved ``procedure`` document, else the default (the site saved none).

    One read (two index queries and a download) is kept on the client for a minute. A document that cannot be read raises: nothing guesses which procedure
    the site has, so a reminder is not computed and a Story is not published on the wrong list."""
    import time

    kept = getattr(client, "_papyrus_story_procedure", None)
    if kept and time.monotonic() - kept[0] < 60:
        return kept[1]
    from .guidelines import GuidelineStore

    found = GuidelineStore(client).read("procedure")
    procedure = DEFAULT_PROCEDURE if found is None else procedure_from_document(found["document"], found["reference"].get("versionNumber"))
    try:
        client._papyrus_story_procedure = (time.monotonic(), procedure)
    except AttributeError:   # a client that cannot hold it reads again next time
        pass
    return procedure


def _metadata_of(row: dict[str, Any]) -> dict[str, Any]:
    value = row.get("metadata")
    if isinstance(value, str):
        try:
            value = json.loads(value) if value else {}
        except json.JSONDecodeError:
            value = {}
    return value if isinstance(value, dict) else {}


def story_facts(client, lineage: str, read_check_run: Callable[[str], dict[str, Any] | None] | None = None, *, read_cover: bool = True,
                skip_early_cover: bool = False, versions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Reads the records once: the current version, the lineage's Assignments with their direction and research packets, and the stored check run.

    The cover evidence (the version's media and the site's design-system settings), the rating and the links are read at every stage, because a Story at the
    idea stage can already hold a full draft and a cover. ``read_cover=False`` skips them (the router and the research worker run under roles that cannot read media).
    ``skip_early_cover=True`` is the saving for the reads that run on every change and do not report the cover (the checklist sync, a board-wide read): it
    leaves them unread for a Story at an early stage. Unread is never missing: the evidence then reads ``unknown`` ("not read"), and the next read that needs
    it (completing the step, ``stories procedure show``, ``stories next``) reads the records.

    ``versions`` are the Story's rows when the caller has just written them: the lineage index is eventually consistent and may not hold them yet."""
    from .assignments import assignment_metadata
    from .assignments_workflow import load_assignment_research_packet_entries
    from .item_language import localization_original
    from .story_reporting import _current_of, story_versions

    versions = versions if versions is not None else story_versions(client, lineage)
    if not versions:
        raise ValueError(f"No story found for lineage {lineage}.")
    current = _current_of(versions)
    assignments = []
    for assignment in client.list_by_index("assignmentsByItemLineageAndCreatedAt", lineage):
        metadata = assignment_metadata(client, assignment)
        direction = metadata.get("direction") or assignment.get("instructions") or metadata.get("instructions")
        try:
            has_packet = bool(load_assignment_research_packet_entries(client, assignment["id"]))
        except Exception:
            has_packet = False
        assignments.append({"id": assignment["id"], "hasDirection": bool(str(direction or "").strip()), "hasResearchPacket": has_packet})
    illustration = None
    try:
        from .story_illustration import inputs_for_item, type_only_inputs

        if read_cover and not (skip_early_cover and (current.get("stage") or "idea") in EARLY_STAGES):
            illustration = inputs_for_item(client, current, _metadata_of(current))
        else:
            illustration = type_only_inputs(current)
    except Exception:  # noqa: BLE001 - the step then reads unknown instead of the Story failing to load
        illustration = None
    rating = None
    try:
        from .story_rating import inputs_for_item as rating_inputs, not_required

        rating = (
            rating_inputs(client, current) if read_cover and not (skip_early_cover and (current.get("stage") or "idea") in EARLY_STAGES) else {**not_required(), "unread": True}
        )
    except Exception:  # noqa: BLE001 - the step then reads unknown instead of the Story failing to load
        rating = None
    related = None
    try:
        related = _related_inputs(client, lineage, current, read_cover=read_cover, skip_early=skip_early_cover)
    except Exception:  # noqa: BLE001 - the step then reads unknown instead of the Story failing to load
        related = None
    check_run, check_run_error = None, False
    try:
        if read_check_run is None:
            from .editorial_commands import read_item_check_run as read_check_run
        check_run = read_check_run(current["id"])
    except Exception:
        check_run_error = True
    return {
        "procedureSpec": procedure_of(client).spec(),
        "lineage": lineage,
        "localizationOf": localization_original(current, getattr(client, "tenant_id", None)),   # the original's lineage when this lineage is a translation, else None
        "stage": current.get("stage") or "idea",
        "versionId": current["id"],
        "versionNumber": int(current.get("versionNumber") or 1),
        "body": current.get("bodyMarkus") or "",
        "metadata": _metadata_of(current),
        "assignments": assignments,
        "checkRun": check_run,
        "checkRunError": check_run_error,
        "illustration": illustration,
        "rating": rating,
        "related": related,
        "versionTimes": {int(row.get("versionNumber") or 0): row.get("versionCreatedAt") for row in versions},
        "textFingerprints": _text_fingerprints(versions),
        "rewrites": _rewrite_versions(versions),
    }


def _related_inputs(client, lineage: str, current: dict[str, Any], *, read_cover: bool, skip_early: bool = False) -> dict[str, Any] | None:
    """The links and stored suggestions the step ``related_content`` reads (story_related_content). Before the draft, or where the cover and rating are not read
    (a role that cannot read the graph), the Story's links are not read at all."""
    from .story_related_content import inputs_for

    stage = current.get("stage") or "idea"
    body = bool(str(current.get("bodyMarkus") or "").strip())
    if not read_cover or (skip_early and stage in EARLY_STAGES):
        return {"lineage": lineage, "early": True, "unread": True, "linkedStories": 0, "linkedReferences": 0, "candidateStories": None, "candidateReferences": None,
                "stories": [], "references": [], "needsRefresh": False}
    outline = _metadata_of(current).get(OUTLINE_KEY)
    if isinstance(outline, dict) and outline.get("versionNumber") is not None:   # a version newer than the outline is the draft (as the draft step reads it)
        draft = int(current.get("versionNumber") or 1) > int(outline["versionNumber"])
    else:
        draft = stage in STAGES_WITH_A_DRAFT
    return inputs_for(client, lineage, current, draft_exists=body and draft)


def _rewrite_versions(versions: list[dict[str, Any]]) -> list[int]:
    """The numbers of the versions saved as a rewrite (``story_change_kind.is_rewrite``): only a rewrite makes a step done for an earlier text stale."""
    from .story_change_kind import is_rewrite

    return sorted(int(row.get("versionNumber") or 0) for row in versions if is_rewrite(row))


def _text_fingerprints(versions: list[dict[str, Any]]) -> dict[int, str]:
    from .story_change_kind import text_fingerprints_by_version

    try:
        return text_fingerprints_by_version(versions)
    except Exception:  # noqa: BLE001 - without fingerprints a done step simply goes stale as before
        return {}


def _check_run_finished(run: dict[str, Any]) -> bool:
    from .editorial_checks import FINISHED_LANE_STATUSES

    lanes = run.get("lanes")
    if not isinstance(lanes, dict):
        return False
    return all((lane or {}).get("status") in FINISHED_LANE_STATUSES for lane in lanes.values() if isinstance(lane, dict))


def _has_error_violation(run: dict[str, Any]) -> bool:
    return any(f.get("status") == "violation" and f.get("severity") == "error" for f in run.get("findings") or [])


def _state_of(step: Step, facts: dict[str, Any]) -> str:
    stage = facts["stage"]
    metadata = facts["metadata"]
    outline = metadata.get(OUTLINE_KEY)
    if step.key == "choose":
        return DONE if stage != "idea" else NOT_DONE
    if step.key == "direction":
        if facts.get("assignmentsUnknown"):
            return UNKNOWN
        return DONE if any(a["hasDirection"] for a in facts["assignments"]) else NOT_DONE
    if step.key == "research":
        if facts.get("assignmentsUnknown"):
            return UNKNOWN
        return DONE if any(a["hasResearchPacket"] for a in facts["assignments"]) else NOT_DONE
    if step.key == "outline":
        return DONE if outline else NOT_DONE
    if step.key == "draft":
        if isinstance(outline, dict) and outline.get("versionNumber") is not None:
            return DONE if facts["versionNumber"] > int(outline["versionNumber"]) else NOT_DONE
        # No outline: a body counts as the draft only from the review stage on. A Story at reporting with a body (an idea's pitch text, a Reference's seeded start) has no draft
        # yet; a person or agent closes the step by hand when the text is the draft.
        return DONE if facts["body"].strip() and stage in STAGES_WITH_A_DRAFT else NOT_DONE
    if step.key == "copy_edit":
        # A check of an idea or an outline is not a copy edit of the draft.
        if _state_of(STEP_BY_KEY["draft"], facts) != DONE:
            return NOT_DONE
        if facts["checkRunError"]:
            return UNKNOWN
        run = facts["checkRun"]
        if run and _check_run_finished(run) and not _has_error_violation(run) and not open_findings(run, facts["metadata"]):
            return DONE
        return NOT_DONE
    if step.key == "fact_check":
        if _state_of(STEP_BY_KEY["draft"], facts) != DONE:
            return NOT_DONE
        from .story_citation_check import citation_check_evidence

        return citation_check_evidence(metadata, facts["body"])[0]
    if step.key == "editor_review":
        review = metadata.get(EDITOR_REVIEW_KEY)
        approved = isinstance(review, dict) and review.get("versionId") == facts["versionId"] and review.get("verdict") == "approve"
        return DONE if approved else NOT_DONE
    if step.key == "illustration":
        from .story_illustration import cover_evidence

        return cover_evidence(facts.get("illustration"))[0]
    if step.key == "rated":
        from .story_rating import rating_evidence

        return rating_evidence(facts.get("rating"))[0]
    if step.key == "related_content":
        from .story_related_content import related_evidence

        return related_evidence(facts.get("related"))[0]
    if step.key == "publish":
        return DONE if stage == "published" else NOT_DONE
    if step.key == COVERAGE_KEY:
        return NOT_DONE if stage == "idea" else NOT_APPLICABLE   # about the pitch: a Story past the idea stage has no item for it and never gets one
    if step.manual:
        return NOT_DONE   # no record proves a lens review; the Story's stored checklist says whether a person or agent did it
    return UNKNOWN


def assess(facts: dict[str, Any], procedure: Procedure | None = None) -> dict[str, Any]:
    """Pure over facts: each step's state from the records (the evidence), the next step and the steps skipped before the Story's current stage.

    This is the evidence view, which the checklist sync reads. ``resolve`` lays the Story's stored checklist over it: that is the answer people read."""
    rows = []
    for step in (procedure or Procedure.from_spec(facts.get("procedureSpec"))).steps:
        rows.append({
            "key": step.key, "title": step.title, "role": step.role, "stage": step.stage, "status": step.status,
            "state": _state_of(step, facts), "command": step.command.replace("{story}", str(facts["lineage"])), "note": step.note,
            "optional": step.optional, "manual": step.manual, "versioned": step.versioned,
        })
        if step.key == "copy_edit" and rows[-1]["state"] == NOT_DONE and facts.get("checkRun"):
            flags = open_findings(facts["checkRun"], facts["metadata"])
            if flags:
                rows[-1]["detail"] = describe_open_findings(flags, facts["versionId"])
        if step.key == "related_content":
            from .story_related_content import related_evidence

            rows[-1]["detail"] = related_evidence(facts.get("related"))[1]   # what is missing and the exact commands, or what proves it
    return _conclude(facts["stage"], rows)


def _conclude(stage: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    next_row = None
    skipped: list[dict[str, Any]] = []
    if stage not in STAGES_WITHOUT_NEXT_STEP:
        pending = [row for row in rows if row["state"] not in CLOSED_STATES]
        next_row = next((row for row in pending if row["status"] == LIVE), None) or (pending[0] if pending else None)
        current_index = CONTENT_ITEM_STAGES.index(stage) if stage in CONTENT_ITEM_STAGES else 0
        optional_keys = {row["key"] for row in rows if row["optional"]}
        skipped = [
            row for row in rows
            if row["state"] == NOT_DONE and row["status"] == LIVE and row["key"] not in optional_keys
            and CONTENT_ITEM_STAGES.index(row["stage"]) < current_index
        ]
    return {"stage": stage, "steps": rows, "next": next_row, "skipped": skipped}


def recorded_version(row: dict[str, Any], version_times: dict[int, Any]) -> tuple[int | None, str]:
    """The Story version a stored step was recorded against, and how we know. A step written since staleness was introduced carries it; an older
    record is placed by its time among the Story's version times; failing both, the version is unknown."""
    if row.get("storyVersion") is not None:
        return int(row["storyVersion"]), "recorded"
    changed = row.get("changedAt")
    earlier = [number for number, at in (version_times or {}).items() if at and changed and str(at) <= str(changed)]
    if earlier:
        return max(earlier), "inferred from the time it was recorded"
    return None, "unknown"


def resolve(assessment: dict[str, Any], stored: list[dict[str, Any]], facts: dict[str, Any]) -> dict[str, Any]:
    """The one answer: the Story's stored checklist decides every step it has an item for; the records only add a ``hint``.

    * a stored ``done``, ``skipped`` or ``not_applicable`` is that state; a stored ``open`` is ``not_done``;
    * a ``done`` of a versioned step (a review lens, the copy edit) recorded against an earlier version is ``stale`` and still remains to do;
    * a step with no stored item (a new template step, or no checklist yet) falls back to what the records prove;
    * ``evidence`` keeps what the records say; ``hint`` is set only where that differs from the answer.

    Adds ``remaining`` (live, required steps not closed, in template order, publishing last), ``blocking`` (those other than publishing that are
    open), ``stale`` and ``status`` (``complete``, ``ready``, ``blocked`` or ``stale``). Returns a new assessment; the argument is not changed."""
    by_key = {row["stepKey"]: row for row in stored}
    current = int(facts["versionNumber"])
    rows = []
    for source in assessment["steps"]:
        row = {**source, "evidence": source["state"], "source": "evidence", "recordedVersion": None, "recordedBasis": None, "freshness": None, "hint": None}
        item = by_key.get(row["key"])
        if item is not None:
            row["source"] = "checklist"
            row["state"] = {"done": DONE, "skipped": SKIPPED, "not_applicable": NOT_APPLICABLE}.get(item.get("state"), NOT_DONE)
            number, basis = recorded_version(item, facts.get("versionTimes") or {})
            row["recordedVersion"], row["recordedBasis"] = number, basis
            fingerprints = facts.get("textFingerprints") or {}
            if row["versioned"] and row["state"] == DONE and number != current:
                recorded = f"v{number}" if number is not None else "an unknown version"
                if (row["key"] not in PICTURE_STEPS and number is not None
                        and fingerprints.get(number) and fingerprints.get(number) == fingerprints.get(current)):
                    row["freshness"] = f"carried: done on v{number}; the text is unchanged in v{current} (only pictures differ)"   # PPY-a2c230
                elif (row["key"] not in PICTURE_STEPS and number is not None and "rewrites" in facts
                      and not any(number < rewrite <= current for rewrite in facts["rewrites"])):
                    row["freshness"] = f"carried: done on v{number}; the versions since are tweaks, and only a rewrite reopens it"   # Ryan, 2026-12-15
                elif not row["manual"] and row["evidence"] == DONE:   # the records prove this step for the current version itself (a passing copy-edit check)
                    row["freshness"] = f"current (recorded against {recorded}; the records prove it for v{current})"
                else:
                    row["state"] = STALE
                    row["freshness"] = f"STALE: recorded against {recorded}, story is now v{current}"
            elif number == current:
                row["freshness"] = "current"
            elif number is None:
                row["freshness"] = "current (the version it was recorded against is unknown)"
            elif row["versioned"] and row["state"] == SKIPPED:
                row["freshness"] = f"carried: skipped on v{number}; it stands until an edit changes the text (a picture-only change keeps it)"
            elif row["versioned"]:
                row["freshness"] = f"current (recorded against v{number}; a {row['state'].replace('_', ' ')} answer is not tied to one version)"
            else:
                row["freshness"] = f"current (recorded against v{number}; this step does not depend on one version)"
            if not row["manual"] and row["evidence"] in (DONE, NOT_DONE):
                if row["evidence"] == DONE and row["state"] not in CLOSED_STATES:
                    row["hint"] = "the records show this is done; the next write to the Story records it on the checklist"
                elif row["evidence"] == NOT_DONE and row["state"] == STALE:
                    row["hint"] = "the records do not show it for the current version either"
        if row["key"] == "fact_check" and row["state"] == DONE and item is not None and facts["stage"] != "published":
            from .story_citation_check import DONE as CHECKED, citation_check_evidence

            found, reason = citation_check_evidence(facts["metadata"], facts["body"])
            if found != CHECKED:   # the publish gate's own test: a check recorded for other text does not stand, tweak versions or not
                row["state"] = STALE
                row["freshness"] = f"STALE: {reason}"
                row["hint"] = reason
        if row["key"] == "copy_edit" and row.get("detail") and row["state"] in (NOT_DONE, STALE):
            row["hint"] = row["detail"]
        if row["key"] == "related_content":
            if row["state"] in (NOT_DONE, STALE):
                row["hint"] = row.get("detail")   # the step's state names what is missing and the exact command
            elif row["state"] == SKIPPED and item is not None:
                row["skipReason"] = item.get("reason")
                row["hint"] = f"skipped with a reason: {item.get('reason')}. The records show: {row.get('detail')}"
        if row["evidence"] == NOT_APPLICABLE and row["state"] == NOT_DONE:   # the Story's type does not need this step (the type changed after the item was made)
            row["state"] = NOT_APPLICABLE
        row["historic"] = bool(
            assessment["stage"] == "published" and item is None and row["key"] in ADDED_AFTER_PUBLISH_KEYS and row["evidence"] != DONE
        )
        if row["historic"]:
            row["hint"] = "published before this step existed; it is not required of the published record (a revision must close it)"
        rows.append(row)
    resolved = _conclude(assessment["stage"], rows)
    live = [row for row in rows if row["status"] == LIVE and not row["optional"] and not row["historic"]]
    remaining = [] if assessment["stage"] in ("spiked", "held") else [row for row in live if row["state"] not in CLOSED_STATES]
    blocking = [row for row in remaining if row["key"] != "publish" and row["state"] == NOT_DONE]
    stale = [row for row in remaining if row["state"] == STALE]
    status = "blocked" if blocking else "stale" if stale else "ready" if remaining else "complete"
    if assessment["stage"] not in STAGES_WITHOUT_NEXT_STEP:
        resolved["next"] = remaining[0] if remaining else None   # the first thing still to do; a step that is off or not built is never next
    return {**resolved, "remaining": remaining, "blocking": blocking, "stale": stale, "status": status}


def status_text(resolved: dict[str, Any]) -> str:
    remaining, blocking, stale = resolved["remaining"], resolved["blocking"], resolved["stale"]
    names = lambda items: ", ".join(row["key"] for row in items)  # noqa: E731
    skipped = "".join(f"; skipped with a reason: {row['key']} ({row.get('skipReason')})" for row in resolved["steps"] if row.get("skipReason") and row["state"] == SKIPPED)
    return _status_core(resolved, remaining, blocking, stale, names) + skipped


def _status_core(resolved, remaining, blocking, stale, names) -> str:
    if resolved["status"] == "complete":
        return "nothing remains"
    if resolved["status"] == "blocked":
        text = f"{len(remaining)} remain; publishing is blocked by {len(blocking)} open required step(s): {names(blocking)}"
        return text + (f"; stale: {names(stale)}" if stale else "")
    if resolved["status"] == "stale":
        return f"{len(remaining)} remain; none is open, but {len(stale)} recorded step(s) are stale and need doing again for this version: {names(stale)}"
    return f"{len(remaining)} remain; only publishing is left"


def process_text(assessment: dict[str, Any]) -> str:
    """The procedure as an agent reads it in its context pack: where the Story is, what is done, what is next and what comes after."""
    def named(row: dict[str, Any]) -> str:
        return row["key"] + ({OFF: " (off)", NOT_BUILT: " (not built)"}.get(row["status"], ""))

    rows = assessment["steps"]
    upcoming = [row for row in rows if row["state"] != DONE and row is not assessment["next"]]
    next_row = assessment["next"]
    lines = [f"Stage: {assessment['stage']}",
             "Done: " + (", ".join(row["key"] for row in rows if row["state"] == DONE) or "nothing yet"),
             f"Next: {next_row['title']} ({next_row['role']})" if next_row else "Next: nothing; the Story is not in progress"]
    if next_row and upcoming:
        lines.append("Not done: " + ", ".join(named(row) for row in upcoming))
    if assessment["skipped"]:
        lines.append("Skipped earlier: " + ", ".join(row["key"] for row in assessment["skipped"]))
    return "\n".join(lines)


def _command_text(row: dict[str, Any]) -> str:
    if row["status"] == OFF:
        return f"off: {row['note']}"
    if row["status"] == NOT_BUILT:
        return f"not built: {row['note']}"
    return row["command"]


def next_lines(assessment: dict[str, Any]) -> list[str]:
    lines = []
    row = assessment["next"]
    if row:
        lines.append("\t".join(["next", row["key"], row["role"], row["title"], _command_text(row)]))
    for skipped in assessment["skipped"]:
        lines.append("\t".join(["skipped", skipped["key"], skipped["title"]]))
    return lines


def status_lines(resolved: dict[str, Any]) -> list[str]:
    return ["\t".join(["status", resolved["status"], str(len(resolved["remaining"])), status_text(resolved)])]


def version_lines(resolved: dict[str, Any]) -> list[str]:
    """One line per step with a stored item: the version it was recorded against, how we know, and ``current`` or ``STALE: ...``."""
    lines = []
    for row in resolved["steps"]:
        if row.get("source") != "checklist":
            continue
        recorded = f"recorded against v{row['recordedVersion']} ({row['recordedBasis']})" if row["recordedVersion"] is not None else "recorded against an unknown version"
        lines.append("\t".join(["version", row["key"], recorded, row["freshness"] or ""]))
    return lines


def hint_lines(resolved: dict[str, Any]) -> list[str]:
    return ["\t".join(["hint", row["key"], row["hint"]]) for row in resolved["steps"] if row.get("hint")]


def remaining_lines(resolved: dict[str, Any]) -> list[str]:
    """One line per step still to do, in order: the single list of what remains. The first is the ``next`` line."""
    return ["\t".join(["remaining", row["key"], "stale" if row["state"] == STALE else "open", row["title"], _command_text(row)]) for row in resolved["remaining"]]


def step_lines(assessment: dict[str, Any]) -> list[str]:
    return ["\t".join(["step", row["key"], row["state"], row["status"], row["stage"], row["role"], row["title"]]) for row in assessment["steps"]]


def reminder_assessment(client, lineage: str, read_check_run=None, *, sync_checklist: bool = False, read_cover: bool = True,
                        skip_early_cover: bool = False) -> dict[str, Any] | None:
    """The assessment for a reminder after a write; a failure prints one line to stderr and returns None, never raises.

    ``sync_checklist`` is for a reminder printed after a write: the same facts then bring the Story's stored checklist up to date once
    (new template steps open, evidence marks steps done). It never fails the write either; a problem prints one line to stderr.

    ``read_cover=False`` leaves the cover and rating records unread (the Story's stored checklist still answers for those steps): a context pack is built under roles that cannot read media.
    ``skip_early_cover=True`` leaves them unread for a Story at the idea stage (the reminder after every write); those steps then read ``unknown``, never missing."""
    try:
        facts = story_facts(client, lineage, read_check_run, read_cover=read_cover, skip_early_cover=skip_early_cover)
        assessment = assess(facts)
    except Exception as error:
        print(f"next\tnot computed\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)
        return None
    if sync_checklist:
        from .story_checklist import sync_quietly

        sync_quietly(client, lineage, facts=facts, assessment=assessment)
    try:   # the stored checklist decides; if it cannot be read, the reminder falls back to the records
        from .story_checklist import read_steps

        return resolve(assessment, read_steps(client, lineage), facts)
    except Exception:  # noqa: BLE001
        return assessment


def print_reminder(client, lineage: str, read_check_run=None) -> dict[str, Any] | None:
    assessment = reminder_assessment(client, lineage, read_check_run, sync_checklist=True, skip_early_cover=True)
    print_next_lines(assessment)
    return assessment


def print_next_lines(assessment: dict[str, Any] | None) -> None:
    if assessment is not None:
        for line in next_lines(assessment):
            print(line)
