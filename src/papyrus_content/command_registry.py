"""The one definition of the commands a person or an agent can run on a site, shared by the CLI and the hosted MCP server.

A command is reached by its grammar words, ``papyrus <group> <verb>``, on the hosted ``papyrus`` and ``papyrus_write`` tools and on the CLI; there is no
per-command MCP tool. Its arguments are the same on both: the CLI flag ``--lineage-id`` is the argument ``lineageId``. The CLI and the hosted tools both
end in the same handler on ``StaffReads`` (``command_runner.run_command``), so a command has one implementation, one argument schema and one description.
Only the two reader commands are named tools (``READER_TOOLS``), and only for a reader principal.

A command whose CLI route predates the registry keeps its own CLI implementation (``cli_native``); ``CLI_NATIVE_ROUTES_OUTSIDE_THE_REGISTRY_SCHEMA``
lists them so the drift test fails for any new command that is added to one surface only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .reference_policy import REFERENCE_REJECTION_REASON_CODES

STRING = {"type": "string", "minLength": 1}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 100}
STARS = {"type": "integer", "minimum": 1, "maximum": 5}
LINEAGE = {"lineageId": STRING}
VERSION = {**LINEAGE, "expectedCurrentVersionId": STRING}
REVISION = {**VERSION, "expectedRevision": STRING}
INSTRUCTION = {"onInstructionOf": STRING, "quote": STRING}   # whose instruction an agent followed, and their words: optional records
PAGE = {"limit": LIMIT, "nextToken": STRING}
# --- ranked discovery (PPY-388a28) ---
from .content_item_lifecycle import CONTENT_ITEM_STAGES, RETIRED_STAGE  # noqa: E402

STAGE = {"type": "string", "enum": [*CONTENT_ITEM_STAGES, RETIRED_STAGE]}
# The Story types a site offers are its own (``storyTypes`` in its projection.json), so the rule names no list; the handler checks the name (``story_types.checked_type_argument``).
STORY_TYPE = {"type": "string", "minLength": 1}
STORY_DISCOVERY = {"stage": STAGE, "status": STRING, "type": STORY_TYPE, "section": STRING, "minStars": STARS,
                   "since": STRING, "includeArchived": {"type": "boolean"}, "language": STRING,
                   "sort": {"type": "string", "enum": ["quality", "recent", "stars"]}, **PAGE}
REFERENCE_DISCOVERY = {"status": {"type": "string", "enum": ["pending", "accepted", "rejected"]}, "section": STRING, "minStars": STARS,
                       "minPrediction": {"type": "number", "minimum": 0, "maximum": 1}, "since": STRING,
                       "sort": {"type": "string", "enum": ["quality", "recent", "stars", "prediction"]}, **PAGE}
STORY_LIST = {"stage": STAGE, "status": STRING, "type": STORY_TYPE, "since": STRING, "includeTranslations": {"type": "boolean"}, **PAGE}
REFERENCE_LIST = {"status": {"type": "string", "enum": ["pending", "accepted", "rejected"]}, "since": STRING, "sort": {"type": "string", "enum": ["recent", "prediction"]}, **PAGE}
# --- end ranked discovery ---

STORY_FLAG = {"lineageId": "story"}
PROPOSAL_ID = {"id": STRING}
ACTOR = {"actor": {"type": "string", "enum": ["ai", "human"]}}

STAFF = "staff"
READER = "reader"


@dataclass(frozen=True)
class RegisteredCommand:
    group: str
    command: str
    audience: str
    handler: str
    required: dict[str, dict] = field(default_factory=dict)
    optional: dict[str, dict] = field(default_factory=dict)
    # Only the reader commands, which have no Verb, carry a description; a staff command's text is its Verb's summary and help.
    description: str = ""
    cli_native: bool = False
    cli_available: bool = True
    writes: str = "reads"
    cli_flag_aliases: dict[str, str] = field(default_factory=dict)
    operator_extra: dict[str, dict] = field(default_factory=dict)
    operator_optional: tuple[str, ...] = ()
    operator_rules: dict[str, dict] = field(default_factory=dict)
    signed_in_only: bool = False
    # --- automation and distribution (PPY-50ce3b) ---
    # The row of the operation table (images/operations.py) this command runs; its handler is "run_operation".
    operation: str = ""

    @property
    def route(self) -> str:
        return f"{self.group}:{self.command}"

    def schema_for(self, is_operator: bool) -> dict[str, Any]:
        properties = {**self.required, **self.optional}
        required = list(self.required)
        if is_operator:
            properties = {**properties, **self.operator_extra, **self.operator_rules}
            required = [name for name in required if name not in self.operator_optional]
        return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}

    @property
    def input_schema(self) -> dict[str, Any]:
        return self.schema_for(False)


def _command(group: str, command: str, audience: str, handler: str, required: dict | None = None, optional: dict | None = None,
             **flags: bool | str | dict) -> RegisteredCommand:
    return RegisteredCommand(group, command, audience, handler, required or {}, optional or {}, **flags)


# --- stories group (PPY-617c64, PPY-802c06) ---
STAGE_AT_CREATE = {"type": "string", "enum": ["idea", "reporting"]}
ROLE = {"type": "string", "maxLength": 60}   # an optional label: consulted, cited, based_on, see_also or any short label (story_reporting.normalize_role)
STEP_STATE = {"type": "string", "enum": ["done", "skipped", "not_applicable"]}
SLUG = {"type": "string", "pattern": "^[a-z0-9]+(-[a-z0-9]+)*$"}
REASON = {"type": "string", "minLength": 1, "maxLength": 1000}
from .hints.receipts import FLAG_RULE as GUIDANCE   # noqa: E402 - a picture write quotes the guidance receipts it holds (PPY-66fe84)
_STORY_NEW = {"writes": "writes", "signed_in_only": True}   # every new stories command: a write, reached only through the grammar
# --- end stories group ---

_TOPIC_SCOPE = {"run": STRING, "section": STRING, "period": {"type": "string", "enum": ["week", "month", "quarter", "year"]}, "fromDay": STRING, "toDay": STRING,
                "sample": {"type": "integer", "minimum": 1}, "seed": STRING}
REGISTRY: tuple[RegisteredCommand, ...] = (
    _command("references", "search", STAFF, "reference_search", {"query": STRING}, REFERENCE_DISCOVERY),
    _command("references", "show", STAFF, "reference_get", LINEAGE),
    _command("knowledge", "concepts-search", STAFF, "knowledge_concept_search", {}, {"query": STRING, "list": {"type": "boolean"}, **PAGE}),
    _command("knowledge", "concepts-show", STAFF, "knowledge_concept_show", {"id": STRING}),
    _command("ideas", "leads-list", STAFF, "ideas_leads_list", {}, PAGE),
    _command("ideas", "leads-show", STAFF, "ideas_leads_show", {"id": STRING}),
    _command("topics", "model", STAFF, "topics_model", {}, {"section": STRING, "period": {"type": "string", "enum": ["week", "month", "quarter", "year"]}, "fromDay": STRING, "toDay": STRING,
                                                            "sample": {"type": "integer", "minimum": 1}, "seed": STRING, "dryRun": {"type": "boolean"}},
             writes="writes"),   # records a run (and, with --dry-run, only previews): a signed-in session's write goes through the topicsWrite door (PPY-39cc01)
    _command("topics", "list", STAFF, "topics_list", {}, {**_TOPIC_SCOPE, "uncovered": {"type": "boolean"}}),
    _command("topics", "context", STAFF, "topics_context", {}, _TOPIC_SCOPE, writes="writes"),
    _command("topics", "show", STAFF, "topics_show", {"id": STRING}, _TOPIC_SCOPE),
    _command("topics", "members", STAFF, "topics_members", {"id": STRING}, {**_TOPIC_SCOPE, **PAGE}),
    _command("stories", "search", STAFF, "story_search", {"query": STRING}, STORY_DISCOVERY),
    _command("stories", "coverage", STAFF, "story_coverage", {}, {**LINEAGE, "reference": STRING, "url": STRING, "text": STRING, "limit": LIMIT}, **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "show", STAFF, "story_get", LINEAGE, {"version": {"type": "integer", "minimum": 1}, "bucket": {"type": "string", "enum": ["day", "week", "none"]}}),
    _command("stories", "check-lenses", STAFF, "story_check_lenses", LINEAGE, {"lens": {"type": "string", "enum": ["people", "agents", "search", "social"]}, "noNetwork": {"type": "boolean"}}, **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "import-translation", STAFF, "story_import_translation", {**LINEAGE, "language": STRING, "body": STRING, "writtenBy": STRING, "reason": STRING},
             {"frontMatter": STRING, "draftingByAi": {"type": "boolean"}, "dryRun": {"type": "boolean"}, "includeText": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "versions-list", STAFF, "story_versions_list", LINEAGE),
    _command("stories", "preview-show", STAFF, "story_preview_show", LINEAGE, {"version": {"type": "integer", "minimum": 1}, "full": {"type": "boolean"}}),
    _command("stories", "preview-link", STAFF, "story_preview_link", LINEAGE, {"version": {"type": "integer", "minimum": 1}}, **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "evidence-list", STAFF, "story_evidence_list", LINEAGE, PAGE),
    _command("stories", "procedure-show", STAFF, "story_procedure_show", LINEAGE, {"verbose": {"type": "boolean"}}),
    # PPY-50ce3b: the Story is optional here and required of anyone who is not an operator (the handler says so); queue, status, type and section narrow one Story's list.
    _command("assignments", "list", STAFF, "assignments_list", {}, {"storyLineageId": STRING, "queue": STRING, "status": STRING, "type": STRING, "section": STRING, **PAGE},
             operator_extra={"backend": STRING}),
    _command("assignments", "show", STAFF, "assignment_get", {"id": STRING}, cli_flag_aliases={"id": "assignment"}),
    _command("stories", "save-revision", STAFF, "story_save_revision", {**VERSION, "body": STRING, "reason": STRING}, {"frontMatter": {"type": "string"}, "outline": {"type": "boolean"}, "rewrite": {"type": "boolean"}, "guidance": GUIDANCE}, writes="writes"),
    _command("references", "approve", STAFF, "reference_approve", {**REVISION, "decision": {"type": "string", "enum": ["accept", "reject"]}},
             {"note": STRING, "reasonCode": {"type": "string", "enum": sorted(REFERENCE_REJECTION_REASON_CODES)}, **INSTRUCTION}, writes="writes"),
    _command("references", "reject", STAFF, "reference_reject", {**REVISION, "decision": {"type": "string", "enum": ["accept", "reject"]}},
             {"note": STRING, "reasonCode": {"type": "string", "enum": sorted(REFERENCE_REJECTION_REASON_CODES)}, **INSTRUCTION}, writes="writes"),
    _command("references", "set-rating", STAFF, "reference_set_rating", {**REVISION, "stars": STARS}, INSTRUCTION, writes="writes"),
    _command("stories", "set-rating", STAFF, "story_set_rating", {**REVISION, "stars": STARS}, {"dryRun": {"type": "boolean"}, "agentLabel": STRING},
             writes="writes"),
    # PPY-50ce3b: the subject is optional here and required of anyone who is not an operator, except for publish approvals (the handler says so); kind narrows by what raised the review.
    _command("reviews", "list", STAFF, "reviews_list", {},
             {"subjectType": STRING, "subjectId": STRING, "state": STRING, "mode": STRING, "kind": {"type": "string", "enum": ["flag", "soft-review", "hard-gate", "publish-approval", "handoff"]}, **PAGE},
             operator_extra={"raisedBy": STRING}),
    _command("reviews", "show", STAFF, "review_get", {"id": STRING}),
    _command("reviews", "answer", STAFF, "review_answer", {"id": STRING, "expectedRevision": STRING, "decision": STRING}, {"feedback": STRING, "steer": STRING, "onInstructionOf": STRING, "quote": STRING}, writes="writes",
             operator_optional=("expectedRevision",)),
    _command("reviews", "reopen", STAFF, "review_reopen", {"id": STRING}, {"note": STRING, "onInstructionOf": STRING, "quote": STRING}, writes="writes"),
    _command("stories", "request-publish", STAFF, "story_request_publish", VERSION, writes="writes"),
    # --- CLI front end (PPY-6326a5 slice): reached by their words ---
    _command("sites", "list", STAFF, "sites_list"),
    _command("today", "show", STAFF, "today", {},
             {"day": STRING, "timeZone": STRING, "runs": {"type": "boolean"}, "attentionLimit": {"type": "integer", "minimum": 1, "maximum": 200}, "attentionNextToken": STRING}),
    # --- stories group (PPY-617c64, PPY-802c06): grammar-only commands; the others of the group keep their names ---
    _command("stories", "create", STAFF, "story_create", {"title": STRING}, {"type": STRING, "section": STRING, "stage": STAGE_AT_CREATE, "summary": STRING, "reference": STRING, "withAssignment": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "update", STAFF, "story_update", REVISION,
             {"title": STRING, "dek": STRING, "blurb": STRING, "slug": SLUG, "section": STRING, "type": STRING, "reason": REASON}, **_STORY_NEW),
    _command("stories", "save-revision-from-files", STAFF, "story_save_revision_from_files", {**VERSION, "body": STRING, "reason": STRING}, {"images": STRING, "frontMatter": {"type": "string"}, "advance": {"type": "boolean"}, "stage": STRING, "dryRun": {"type": "boolean"}, "rewrite": {"type": "boolean"}, "guidance": GUIDANCE}, **_STORY_NEW),
    _command("stories", "set-stage", STAFF, "story_move_stage", {**REVISION, "stage": STRING}, {"reason": REASON}, **_STORY_NEW),
    _command("stories", "steps-complete", STAFF, "story_complete_step", {**LINEAGE, "step": STRING},
             {"state": STEP_STATE, "reason": STRING, "note": STRING, "evidence": STRING, "onInstructionOf": STRING, "quote": STRING}, **_STORY_NEW),
    _command("stories", "localizations-create", STAFF, "story_localize", {**LINEAGE, "language": STRING}, **_STORY_NEW),
    _command("stories", "localizations-list", STAFF, "story_localizations", LINEAGE,
             **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "references-link", STAFF, "story_link_reference", {**LINEAGE, "reference": STRING},
             {"role": ROLE, "note": STRING, "citationKey": STRING}, **_STORY_NEW),
    _command("stories", "citations-worklist", STAFF, "story_citation_worklist", LINEAGE, {"version": {"type": "integer", "minimum": 1}},
             **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "citations-record", STAFF, "story_record_citation_check", {**LINEAGE, "body": STRING}, {"version": {"type": "integer", "minimum": 1}}, **_STORY_NEW),
    _command("stories", "citations-convert", STAFF, "story_citations_convert", LINEAGE, {"apply": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "tweets-refresh", STAFF, "story_refresh_tweets", LINEAGE, {"post": STRING}, **_STORY_NEW),
    _command("stories", "references-unlink", STAFF, "story_unlink_reference", {**LINEAGE, "reference": STRING}, **_STORY_NEW),
    _command("stories", "concepts-link", STAFF, "story_link_concept", {**LINEAGE, "concept": STRING}, {"note": STRING, "reinstate": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "concepts-unlink", STAFF, "story_unlink_concept", {**LINEAGE, "concept": STRING}, **_STORY_NEW),
    _command("stories", "related-link", STAFF, "story_link_story", {**LINEAGE, "to": STRING}, {"note": STRING, "reinstate": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "related-unlink", STAFF, "story_unlink_story", {**LINEAGE, "to": STRING}, **_STORY_NEW),
    _command("stories", "schedule", STAFF, "story_schedule_publish", {**VERSION, "at": STRING}, **_STORY_NEW),
    _command("stories", "clear-schedule", STAFF, "story_cancel_schedule", LINEAGE, **_STORY_NEW),
    _command("stories", "publish", STAFF, "story_publish", VERSION,
             {"publicCorrection": STRING, "publicEvidenceUrl": STRING, "publicEvidenceLabel": STRING, "noFactualChange": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "history-suppress", STAFF, "story_suppress_history", {**LINEAGE, "correctionId": STRING}, {"assetSha256": STRING}, **_STORY_NEW),
    _command("stories", "unpublish", STAFF, "story_unpublish", {**VERSION, "reason": REASON}, **_STORY_NEW),
    _command("stories", "page-refresh", STAFF, "story_refresh_page", LINEAGE, {"confirm": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "assign-research", STAFF, "story_assign_research", {**LINEAGE, "direction": STRING}, {"type": STRING, "title": STRING}, **_STORY_NEW),
    _command("stories", "page-status", STAFF, "story_page_status", LINEAGE, {"jobKey": STRING}, **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "spike", STAFF, "story_spike", {**REVISION, "reason": REASON}, **_STORY_NEW),
    _command("stories", "retire", STAFF, "story_retire", REVISION,
             {"reason": REASON, "dryRun": {"type": "boolean"}, "undo": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "delete", STAFF, "story_delete", {**REVISION, "reason": REASON}, **_STORY_NEW),
    _command("stories", "clear-rating", STAFF, "story_clear_rating", REVISION, **_STORY_NEW),
    # --- stories operator commands that moved to the grammar: add-note replaces note and agent-note; the caller decides the kind ---
    _command("stories", "notes-create", STAFF, "story_add_note", {**LINEAGE, "body": STRING},
             {"summary": STRING, "kind": {"type": "string", "enum": ["note", "research_packet", "reporting_context_packet", "draft_note", "editor_note"]}, "reference": STRING,
              "version": {"type": "integer", "minimum": 1}, "agent": STRING, "authorLabel": STRING, "dryRun": {"type": "boolean"}}, **_STORY_NEW),
    _command("stories", "links-suggest", STAFF, "story_suggest_links", LINEAGE,
             {"kinds": STRING, "limit": LIMIT, "minScore": {"type": "number", "minimum": 0}, "includeLinked": {"type": "boolean"}}, **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "scheduled-list", STAFF, "story_list_scheduled", {},
             {"storyLineageId": STRING, "from": STRING, "to": STRING, "states": STRING}, **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "times-suggest", STAFF, "story_suggest_publish_time", {},
             {"storyLineageId": STRING}, **{**_STORY_NEW, "writes": "reads"}),
    # --- end stories group ---
    # --- end CLI front end ---
    # --- references and knowledge (PPY-617c64, PPY-08bb30): reached by their words ---
    _command("references", "text-show", STAFF, "reference_read_text", LINEAGE,
             {"offset": {"type": "integer", "minimum": 0}, "length": {"type": "integer", "minimum": 1, "maximum": 50000}}),
    _command("references", "create", STAFF, "reference_add", {"url": {**STRING, "maxLength": 4096}, "title": {**STRING, "maxLength": 1000}, "rationale": {**STRING, "maxLength": 4000}},
             {"stars": STARS, "section": STRING}, writes="writes"),
    _command("references", "uploads-create", STAFF, "reference_upload_create", {**LINEAGE, "filename": STRING, "byteSize": {"type": "integer", "minimum": 1}, "sha256": STRING}, writes="writes"),
    _command("references", "attach-pdf", STAFF, "reference_attach_pdf", LINEAGE, {"upload": STRING, "dryRun": {"type": "boolean"}}, writes="writes", operator_extra={"file": STRING}),
    _command("references", "clear-rating", STAFF, "reference_clear_rating", REVISION, writes="writes"),
    _command("references", "set-section", STAFF, "reference_set_section", REVISION,
             {"section": STRING, "clear": {"type": "boolean"}}, writes="writes"),
    _command("references", "concepts-link", STAFF, "reference_link_concept", {**LINEAGE, "concept": STRING}, {"note": STRING, "reinstate": {"type": "boolean"}}, writes="writes"),
    _command("references", "concepts-unlink", STAFF, "reference_unlink_concept", {**LINEAGE, "concept": STRING}, {"note": STRING}, writes="writes"),
    # --- references operator commands (legacy-routes slice): reached by their words ---
    _command("references", "related-link", STAFF, "reference_link_reference", {**LINEAGE, "toReference": STRING},
             {"predicate": {"type": "string", "enum": ["related_to", "cites", "supports", "contradicts"]}, "note": STRING, "reinstate": {"type": "boolean"}}, writes="writes"),
    # --- end references operator commands ---
    _command("knowledge", "proposals-list", STAFF, "knowledge_proposals_list", {},
             {"kind": {"type": "string", "enum": ["concept", "relation", "cluster"]}, "status": {"type": "string", "enum": ["proposed", "accepted", "rejected", "all"]},
              "concept": STRING, "importRun": STRING, **PAGE}, operator_extra={"all": {"type": "boolean"}}),
    _command("knowledge", "proposals-show", STAFF, "knowledge_proposal_get", PROPOSAL_ID),
    _command("knowledge", "proposals-approve", STAFF, "knowledge_proposal_approve", {**PROPOSAL_ID, "expectedRevision": STRING},
             {"name": STRING, **ACTOR}, writes="writes"),
    _command("knowledge", "proposals-reject", STAFF, "knowledge_proposal_reject", {**PROPOSAL_ID, "expectedRevision": STRING},
             {"reason": {**STRING, "maxLength": 500}, **ACTOR}, writes="writes"),
    _command("knowledge", "related-list", STAFF, "knowledge_concept_related", {"concept": STRING},
             {"limit": LIMIT}),
    _command("knowledge", "concepts-adopt", STAFF, "knowledge_concept_adopt", {"concept": STRING, "expectedRevision": STRING}, ACTOR,
             writes="writes"),
    # --- a Concept, its description and its page: the editor's work, no AWS (PPY-e8c509) ---
    _command("knowledge", "concepts-create", STAFF, "knowledge_concept_create", {"name": {**STRING, "maxLength": 200}},
             {"kind": {**STRING, "maxLength": 60}, "aliases": {**STRING, "maxLength": 500}, "description": {**STRING, "maxLength": 4000},
              "distinctFrom": {**STRING, "maxLength": 500, "repeatable": True}, **ACTOR}, writes="writes"),
    _command("knowledge", "concepts-describe", STAFF, "knowledge_concept_describe", {"concept": STRING, "text": {**STRING, "maxLength": 4000}}, ACTOR, writes="writes"),
    _command("knowledge", "concepts-accept-description", STAFF, "knowledge_concept_accept_description", {"concept": STRING}, ACTOR, writes="writes"),
    _command("knowledge", "concepts-set-page", STAFF, "knowledge_concept_set_page", {"concept": STRING, "set": {"type": "string", "enum": ["yes", "no", "machine"]}}, ACTOR, writes="writes"),
    _command("knowledge", "concepts-publish-page", STAFF, "knowledge_concept_publish_page", {"concept": STRING}, writes="writes"),
    _command("knowledge", "concepts-change-kind", STAFF, "knowledge_concept_change_kind", {"concept": STRING, "kind": STRING}, {"dryRun": {"type": "boolean"}}, writes="writes"),
    _command("knowledge", "concepts-merge", STAFF, "knowledge_concept_merge", {"duplicate": STRING, "into": STRING, "expectedRevision": STRING}, {"dryRun": {"type": "boolean"}}, writes="writes"),
    _command("knowledge", "sections-list", STAFF, "knowledge_sections_list", {}, {"includeDisabled": {"type": "boolean"}}),
    _command("knowledge", "sections-show", STAFF, "knowledge_section_get", {"section": STRING}),
    _command("knowledge", "sections-create", STAFF, "knowledge_section_create", {"id": {**STRING, "maxLength": 64}, "title": {**STRING, "maxLength": 200}, "editorialMission": {**STRING, "maxLength": 4000}, "editorialPolicy": {**STRING, "maxLength": 4000}},
             {"shortTitle": {**STRING, "maxLength": 80}, "type": {"type": "string", "enum": ["canonical", "floating"]}, "sortOrder": {"type": "integer", "minimum": 1, "maximum": 1000},
              "enabled": {"type": "boolean"}}, writes="writes"),
    # A section's text may be cleared (guidance, kill criteria), so these take empty text; mission and policy are refused when empty by the handler. The *File names are the command line's own.
    _command("knowledge", "sections-update", STAFF, "knowledge_section_update", {"id": STRING},
             {"editorialMission": {"type": "string", "maxLength": 20000}, "editorialPolicy": {"type": "string", "maxLength": 20000}, "assignmentGuidance": {"type": "string", "maxLength": 20000},
              "killCriteria": {"type": "string", "maxLength": 20000}, "enabled": {"type": "boolean"}, "dryRun": {"type": "boolean"}},
             operator_extra={"editorialMissionFile": STRING, "editorialPolicyFile": STRING, "assignmentGuidanceFile": STRING, "killCriteriaFile": STRING}, writes="writes"),
    _command("knowledge", "sections-list-concepts", STAFF, "knowledge_section_concepts_list", {"section": STRING}),
    _command("knowledge", "sections-link-concept", STAFF, "knowledge_section_concept_link", {"section": STRING, "concept": STRING},
             {"note": {**STRING, "maxLength": 1000}, "create": {"type": "boolean"}, "displayName": {**STRING, "maxLength": 200}, "dryRun": {"type": "boolean"}}, writes="writes"),
    _command("knowledge", "sections-unlink-concept", STAFF, "knowledge_section_concept_unlink", {"section": STRING, "concept": STRING}, {"dryRun": {"type": "boolean"}}, writes="writes"),
    _command("knowledge", "relations-list", STAFF, "knowledge_relations_list", {},
             {"state": {"type": "string", "enum": ["proposed", "accepted", "rejected", "all"]}, "concept": STRING, **PAGE}, operator_extra={"all": {"type": "boolean"}}),
    # --- end references and knowledge ---
    # --- ranked discovery (PPY-388a28): reached only through the grammar ---
    _command("stories", "list", STAFF, "story_list", None, STORY_LIST),
    _command("references", "list", STAFF, "reference_list", None, REFERENCE_LIST,
             operator_extra={"backend": STRING}),   # command line only: --backend local lists the local pod (legacy-routes slice)
    # --- end ranked discovery ---
    _command("reader", "comment", READER, "reader_comment", {"subject": STRING, "body": STRING}, {"parent": STRING, "ratingContext": {"type": "object"}}, cli_available=False, writes="writes", description="Comment on a subject under the site's reader policy."),
    _command("reader", "submit", READER, "reader_submit", {"url": STRING, "title": STRING}, {"kind": STRING, "note": STRING}, cli_available=False, writes="writes", description="Submit a link under the site's reader policy."),
)

# --- PPY-50ce3b automation and distribution commands ---
from .registry_automation import AUTOMATION_COMMANDS  # noqa: E402

REGISTRY = REGISTRY + AUTOMATION_COMMANDS
# --- end PPY-50ce3b ---
# --- images, figures, guidelines and system command sets (PPY-9ee137, PPY-7f1d9e) ---
from .command_sets import images as _cs_images  # noqa: E402
from .command_sets import figures as _cs_figures  # noqa: E402
from .command_sets import guidelines as _cs_guidelines  # noqa: E402
from .command_sets import system as _cs_system  # noqa: E402

from .command_sets import skills as _cs_skills  # noqa: E402
from .command_sets import files as _cs_files  # noqa: E402

REGISTRY = REGISTRY + _cs_images.COMMANDS + _cs_figures.COMMANDS + _cs_guidelines.COMMANDS + _cs_system.COMMANDS + _cs_skills.COMMANDS + _cs_files.COMMANDS
# --- end images, figures, guidelines and system command sets ---
# --- remaining editorial groups (PPY-e509d3): the two rating commands that run rows of the operation table ---
from .registry_automation import operation_command  # noqa: E402

REGISTRY = REGISTRY + (operation_command("stories", "rating-suggest", "ratings_suggest"), operation_command("stories", "rating-confirm", "ratings_confirm"))
# --- the site's quality rubric (PPY-d1e586): the explicit text the star suggestion's Cyclotron decision starts from, for each Story type and for the whole site ---
REGISTRY = REGISTRY + (
    _command("stories", "quality-show", STAFF, "quality_rubric_show", {}, {"type": STORY_TYPE}, **{**_STORY_NEW, "writes": "reads"}),
    _command("stories", "quality-set-rubric", STAFF, "quality_rubric_set", {"reason": STRING, "expectedCurrentVersionId": STRING},
             {"text": STRING, "type": STORY_TYPE, "clear": {"type": "boolean"}, "onInstructionOf": STRING, "quote": STRING, "agent": STRING}, **_STORY_NEW),
)
# --- end the site's quality rubric ---
# --- end remaining editorial groups ---

BY_ROUTE = {command.route: command for command in REGISTRY}

CLI_NATIVE_ROUTES_OUTSIDE_THE_REGISTRY_SCHEMA = frozenset(command.route for command in REGISTRY if command.cli_native)
COMMANDS_THAT_ARE_NOT_OPERATOR_COMMANDS = frozenset(command.route for command in REGISTRY if not command.cli_available)


def option_name(argument: str) -> str:
    """The CLI flag for a tool argument: ``expectedCurrentVersionId`` is ``--expected-current-version-id``."""
    out = []
    for character in argument:
        out.append(f"-{character.lower()}" if character.isupper() else character)
    return "".join(out)


def argument_name(option: str) -> str:
    head, *rest = option.split("-")
    return head + "".join(word.capitalize() for word in rest)



# --- The papyrus grammar (PPY-b46a52) -------------------------------------------------------------------------------------------------------------
# One grammar, ``<group> [<sub-noun>] <verb> [<id>] [--flag value]``, served by the hosted ``papyrus`` and ``papyrus_write`` tools. Each verb runs one
# registered command; a verb is offered where the site's available commands include its words.

EDITORIAL, SYSTEM_READ, OPERATOR_WRITE = "editorial", "system-read", "operator-write"
# --- PPY-50ce3b: a CLI-only verb that wraps a CLI function which already ran on either lane (signed in with papyrus login, or AWS credentials with --auth iam) ---
CLI_ANY = "cli"
# --- end PPY-50ce3b ---
JOBS = ("Daily & Discovery", "Editorial & Visuals", "Automation", "Knowledge & Distribution", "System & Navigation")


@dataclass(frozen=True)
class Group:
    name: str
    job: str
    summary: str
    stages: tuple[str, ...]
    sub_nouns: dict[str, str] = field(default_factory=dict)
    # --- CLI front end (PPY-6326a5 slice) ---
    # True: the papyrus CLI runs this whole group through the grammar. Set only in the group's own grammar/<group>.py.
    cli_migrated: bool = False
    # The workflow guide that explains the whole group, printed as a "Recipe:" line at the end of the group's help (``papyrus guide NAME``).
    guide: str = ""




@dataclass(frozen=True)
class Positional:
    name: str
    label: str
    variadic: bool = False


@dataclass(frozen=True)
class Verb:
    route: str
    noun: str
    verb: str
    stage: str
    summary: str
    help: str
    examples: tuple[str, ...]
    sub_noun: str = ""
    lane: str = EDITORIAL
    positionals: tuple[Positional, ...] = ()
    flags: dict[str, str] = field(default_factory=dict)
    fixed: dict[str, Any] = field(default_factory=dict)
    required: tuple[str, ...] = ()
    body: str = ""
    # The MCP Apps view that draws this verb's result ("story", "reference" or "queue"); "" is a verb no view draws. The result names it in _meta.papyrus.view.
    view: str = ""
    # --- CLI front end (PPY-6326a5 slice) ---
    # Operator-only arguments (JSON name -> CLI spelling without dashes) that the papyrus CLI accepts and passes through. The hosted tools never accept them.
    cli_flags: dict[str, str] = field(default_factory=dict)
    # Names in cli_flags that only point at local files the command line reads (like --body-file): they do not make the caller an operator and are handed to the staff, not the command.
    local_inputs: tuple[str, ...] = ()
    # Names in local_inputs that name a file the command line WRITES from the answer: name -> the answer's path, as dotted words ("rendering.html"). The hosted tools answer with the
    # content itself, so they have no such flag; the command line writes the file and the answer says where.
    local_outputs: dict[str, str] = field(default_factory=dict)
    # Names in local_inputs the command line must be given: as the file's path or, for a file it reads, as the text the hosted tools take instead (``<name>Text`` or the verb's body).
    required_files: tuple[str, ...] = ()
    # An operator CLI-only verb that wraps an existing CLI function, "package.module:function" (relative to papyrus_content, or absolute). It has route="" (no
    # registered command) and lane OPERATOR_WRITE. The CLI passes the words after the verb, unparsed, to the function as a list; it returns an int or None.
    cli_function: str = ""
    # A wrapped (cli_function) verb states whether it can change the site: what the command's help says under Writes (grammar/_wrapped.py requires it).
    # None, only for a verb built by hand in a test, is treated as a write.
    writes: bool | None = None
    # --- PPY-9ee137 (added to the CLI front end; named in the PR) ---
    # True: the verb runs on this machine and needs no site and no sign-in (figures render, guidelines files check). The CLI runs it with no client; a handler that reads the
    # site makes its own client when it needs one, so the old offline commands keep working with no site selected.
    local: bool = False
    # --- end PPY-9ee137 ---
    # True: picture work, which runs on a person's sign-in and never on the AWS lane (PPY-7ddedb). The site's image door admits the editors group through a
    # user-pool token and names the client the person signed in through; AWS credentials carry neither, so ``papyrus --auth iam`` is refused before anything runs.
    sign_in_only: bool = False
    # --- operator and session groups (PPY-6326a5) ---
    # True: the verb runs before the checkout root guard and before any --site check (login, logout, whoami, doctor and links always did).
    before_site_checks: bool = False
    # --- end operator and session groups ---
    # An operator verb that can also run entirely on this machine: given this flag (and none of ``cloud_with``), it reads and writes only local files, so it needs no
    # AWS credentials (system pages project --from-dir DIR --out DIR).
    local_with: str = ""
    cloud_with: tuple[str, ...] = ()
    # The workflow guide that teaches the whole flow this command is a step of, printed as a "Recipe:" line at the end of the command's help (``papyrus guide NAME``).
    guide: str = ""
    # A wrapped (cli_function) verb states the flags its function takes: flag spelling (no dashes) -> a JSON-schema rule ({"type": "string" | "integer" | "number" | "boolean",
    # "enum": [...], "repeatable": True}); a positional is named here too (see ``positionals``) and ``required`` lists the ones that must be given. The grammar checks the
    # line against it (an unknown flag, a missing required one or a bad value answers with the usage line and runs nothing) and then hands the words to the function unchanged.
    # {} is a verb that takes no flag. None is only for a verb built by hand in a test: grammar/_wrapped.py requires every wrapped verb to declare its flags.
    options: dict[str, Any] | None = None

    def runs_locally(self, argv) -> bool:
        """True when this run touches nothing but local files: a local verb, or ``local_with`` given without any of ``cloud_with``."""
        if self.local:
            return True
        flags = {str(word).split("=", 1)[0] for word in (argv or ()) if str(word).startswith("--")}
        return bool(self.local_with) and self.local_with in flags and not flags & set(self.cloud_with)

    @property
    def path(self) -> tuple[str, ...]:
        return tuple(word for word in (self.noun, self.sub_noun, self.verb) if word)

    @property
    def words(self) -> str:
        return " ".join(self.path)

    @property
    def command(self) -> RegisteredCommand:
        return BY_ROUTE[self.route]

    @property
    def access(self) -> str:
        if self.cli_function:
            return "read" if self.writes is False else "write"
        return "read" if self.command.writes == "reads" else "write"

    def flag_name(self, argument: str) -> str:
        """The flag spelling (without dashes) for a tool argument."""
        return self.flags.get(argument, option_name(argument))

    def flag_spellings(self, cli: bool = False) -> dict[str, str]:
        """Every flag the verb accepts, spelled without dashes, mapped to the tool argument it fills: the schema's arguments minus the positionals and fixed
        values, plus each positional's label (``--id``)."""
        positional = {item.name for item in self.positionals}
        if self.cli_function:
            result = {name: name for name in (self.options or {}) if name not in positional}
            result.update({item.label: item.name for item in self.positionals})
            return result
        result = {self.flag_name(name): name for name in self.command.schema_for(False)["properties"] if name not in positional and name not in self.fixed}
        result.update({item.label: item.name for item in self.positionals})
        if cli:
            result.update({spelling: name for name, spelling in self.cli_flags.items()})
        return result


REV_FLAGS = {"expectedCurrentVersionId": "version-id", "expectedRevision": "revision"}
ID = Positional("lineageId", "id")
RID = Positional("id", "id")
QUERY = Positional("query", "query", variadic=True)

PAGE_HELP = "--limit sets how many results to return (1 to 100); pass --next-token from the previous page to continue."
STALE = "Quote the --version-id and --revision that show printed for it; a stale pair is refused as a stale revision, so read the record again and retry."

# One module per group under papyrus_content/grammar; a new group is a new file and one line here. The order is the display order of Layer 1 within a job.
from .grammar import (  # noqa: E402
    today as _today, references as _references, reviews as _reviews, stories as _stories, assignments as _assignments, knowledge as _knowledge,
    sites as _sites, search_verbs as _search_verbs,
    system as _system,
    procedures as _procedures,
    monitors as _monitors,
    announcements as _announcements,
    session as _session,
    pods as _pods,
)
from .grammar import images as _images, figures as _figures, guidelines as _guidelines  # noqa: E402
from .grammar import skills as _skills  # noqa: E402
from .grammar import files as _files  # noqa: E402
# --- remaining editorial groups (PPY-e509d3) ---
from .grammar import ideas as _ideas  # noqa: E402
from .grammar import topics as _topics  # noqa: E402
from .grammar import editions as _editions  # noqa: E402
from .grammar import videos as _videos  # noqa: E402
from .grammar import readers as _readers  # noqa: E402
from .grammar import stories_extra as _stories_extra  # noqa: E402
# --- end remaining editorial groups ---

# today leads Daily & Discovery; sites sits under System & Navigation, ahead of help and guide.
_GROUP_MODULES = (
    _today,
    _references,
    _reviews,
    _stories,
    _assignments,
    _procedures,
    _monitors,
    _knowledge,
    _announcements,
    _pods,
    _images,
    _figures,
    _guidelines,
    _skills,
    _files,
    _sites,
    _session,
    _system,
    _search_verbs,   # verbs only (no GROUP): stories list/search, references list/search (PPY-388a28)
    _stories_extra,  # verbs only (no GROUP): stories rating suggest, confirm-rating, raise-rating-review, backfill-reference-links (PPY-e509d3)
    _ideas,
    _topics,
    _editions,
    _videos,
    _readers,
)
# --- operator and session groups (PPY-6326a5): a module may export GROUPS (the session module has five) instead of one GROUP ---
def _module_groups(module) -> tuple[Group, ...]:
    return (*getattr(module, "GROUPS", ()), *((module.GROUP,) if hasattr(module, "GROUP") else ()))


GROUPS: tuple[Group, ...] = tuple(group for module in _GROUP_MODULES for group in _module_groups(module))   # a verbs-only module has no GROUP
# --- end operator and session groups ---
# --- workflow guide pointers: the Recipe line of a command's and a group's help (guide_pointers.py) ---
from dataclasses import replace as _replace  # noqa: E402
from .guide_pointers import GUIDE_GROUPS as _GUIDE_GROUPS, GUIDE_OF_COMMAND as _GUIDE_OF_COMMAND  # noqa: E402

GROUPS = tuple(_replace(group, guide=group.guide or _GUIDE_GROUPS.get(group.name, "")) for group in GROUPS)
GRAMMAR: tuple[Verb, ...] = tuple(_replace(verb, guide=verb.guide or _GUIDE_OF_COMMAND.get(verb.words, "")) for module in _GROUP_MODULES for verb in module.VERBS)
# --- end workflow guide pointers ---
# --- parity modules (papyrus_content/parity): a verb moved onto the caller's token is declared in its own file there and found here, so a move edits nothing shared ---
from . import parity as _parity  # noqa: E402

PARITY = _parity.merge(_parity.discover(), registry=REGISTRY, grammar=GRAMMAR, groups=GROUPS)
REGISTRY, GRAMMAR = PARITY.registry, PARITY.grammar
BY_ROUTE.update({command.route: command for command in PARITY.new_commands})
CLI_NATIVE_ROUTES_OUTSIDE_THE_REGISTRY_SCHEMA = frozenset(command.route for command in REGISTRY if command.cli_native)
COMMANDS_THAT_ARE_NOT_OPERATOR_COMMANDS = frozenset(command.route for command in REGISTRY if not command.cli_available)
# --- end parity modules ---

GROUPS_BY_NAME = {group.name: group for group in GROUPS}
BY_PATH = {verb.path: verb for verb in GRAMMAR}
#: The two reader commands are the only named MCP tools, for a reader principal (a site subject verified through Reader Steering). Staff reach every command by its words.
READER_TOOLS = {f"{command.group}_{command.command}": command for command in REGISTRY if command.audience == READER}
#: The words of every staff verb that runs a registered command: what a site could offer. ``StaffReads.available_commands`` starts from this and a site removes what it cannot serve.
STAFF_COMMAND_WORDS = frozenset(verb.words for verb in GRAMMAR if verb.route and verb.command.audience == STAFF)


def verb_words(*phrases: str) -> frozenset[str]:
    """The words of grammar verbs, checked: a phrase that is not a verb (a typo, a renamed command) fails when the module that names it is imported."""
    unknown = [phrase for phrase in phrases if tuple(phrase.split()) not in BY_PATH]
    if unknown:
        raise ValueError(f"Not grammar words: {unknown}")
    return frozenset(phrases)
VERBS_BY_ROUTE: dict[str, tuple[Verb, ...]] = {}
for _verb in GRAMMAR:
    if not _verb.route:   # a cli_function verb has no registered command
        continue
    VERBS_BY_ROUTE[_verb.route] = (*VERBS_BY_ROUTE.get(_verb.route, ()), _verb)


# --- CLI front end (PPY-6326a5 slice) -------------------------------------------------------------------------------------------------------------
# A group marks itself migrated in its own grammar/<group>.py (``GROUP = Group(..., cli_migrated=True)``) and may add ``TEXT_RENDERERS``.
CLI_GROUPS = frozenset(group.name for group in GROUPS if group.cli_migrated)
TEXT_RENDERERS = {words: render for module in _GROUP_MODULES for words, render in getattr(module, "TEXT_RENDERERS", {}).items()}
GRAMMAR_CLI_ROUTES = frozenset(verb.route for verb in GRAMMAR if verb.route and GROUPS_BY_NAME[verb.noun].cli_migrated)

GENERATED_CLI_COMMANDS = tuple(command for command in REGISTRY if command.cli_available and not command.cli_native and command.route not in GRAMMAR_CLI_ROUTES)
GENERATED_CLI_ROUTES = frozenset(command.route for command in GENERATED_CLI_COMMANDS)
# --- end CLI front end ---
