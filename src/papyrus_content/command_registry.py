"""The one definition of the commands a person or an agent can run on a site, shared by the CLI and the hosted MCP server.

Each command is named by its CLI route, ``papyrus <group> <command>``. The MCP tool carries the same name with an underscore between group and
command (``stories next`` is the tool ``stories_next``), and takes the same arguments: the CLI flag ``--lineage-id`` is the tool argument
``lineageId``. The CLI runs every registered command through ``run_registered_command`` and the MCP service through ``call_tool``; both end in the
same handler on ``StaffReads``, so a command has one implementation, one argument schema and one description.

A command whose CLI route predates the registry keeps its own CLI implementation (``cli_native``); ``CLI_NATIVE_ROUTES_OUTSIDE_THE_REGISTRY_SCHEMA``
lists them so the drift test fails for any new command that is added to one surface only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

STRING = {"type": "string", "minLength": 1}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 100}
STARS = {"type": "integer", "minimum": 1, "maximum": 5}
LINEAGE = {"lineageId": STRING}
VERSION = {**LINEAGE, "expectedCurrentVersionId": STRING}
REVISION = {**VERSION, "expectedRevision": STRING}
PAGE = {"limit": LIMIT, "nextToken": STRING}

STORY_FLAG = {"lineageId": "story"}

STAFF = "staff"
READER = "reader"


@dataclass(frozen=True)
class RegisteredCommand:
    group: str
    command: str
    audience: str
    handler: str
    description: str
    required: dict[str, dict] = field(default_factory=dict)
    optional: dict[str, dict] = field(default_factory=dict)
    cli_native: bool = False
    cli_available: bool = True
    writes: str = "reads"
    cli_flag_aliases: dict[str, str] = field(default_factory=dict)
    operator_extra: dict[str, dict] = field(default_factory=dict)
    operator_optional: tuple[str, ...] = ()
    operator_rules: dict[str, dict] = field(default_factory=dict)
    signed_in_only: bool = False

    @property
    def route(self) -> str:
        return f"{self.group}:{self.command}"

    @property
    def tool_name(self) -> str:
        return f"{self.group}_{self.command}"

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


def _command(group: str, command: str, audience: str, handler: str, description: str, required: dict | None = None, optional: dict | None = None,
             **flags: bool | str | dict) -> RegisteredCommand:
    return RegisteredCommand(group, command, audience, handler, description, required or {}, optional or {}, **flags)


REGISTRY: tuple[RegisteredCommand, ...] = (
    _command("references", "search", STAFF, "reference_search", "Find current References whose title or source address contains a phrase (any case). Each hit carries lineageId, id (the expectedCurrentVersionId for references_decide and references_set-stars), updatedAt (also revision: the expectedRevision), starRating, curationStatus, sourceUri, title and the Cyclotron prediction (predictedAcceptProbability). A search that runs past its time budget returns partial: true and a nextToken; call again with it to keep searching.", {"query": STRING}, PAGE,
             signed_in_only=True, operator_extra={"show": {"type": "string", "enum": ["unrated", "rated", "accepted", "rejected", "all"]}, "cursor": STRING}),
    _command("references", "show", STAFF, "reference_get", "Read a current Reference: lineageId, id (the expectedCurrentVersionId for references_decide and references_set-stars), updatedAt (also revision: the expectedRevision), starRating, curationStatus, sourceUri, title and the Cyclotron prediction (predictedAcceptProbability, predictionDecidedAt).", LINEAGE, cli_native=True),
    _command("references", "concept-search", STAFF, "concept_search", "Find concepts matching a phrase.", {"query": STRING}, PAGE),
    _command("references", "concept-get", STAFF, "concept_get", "Read a concept.", {"id": STRING}),
    _command("stories", "search", STAFF, "story_search", "Find current Stories whose title, headline, subtitle, blurb or text contain a phrase (any case), newest first. Spiked and retired Stories are left out unless includeInactive is true. Translations are left out unless language names their language (for example es-419) or is all. A search that runs past its time budget returns the matches so far with partial: true and a nextToken; call again with it to keep searching older Stories.", {"query": STRING}, {**PAGE, "includeInactive": {"type": "boolean"}, "language": STRING}),
    _command("stories", "show", STAFF, "story_get", "Read the current version of a Story with its editorial metadata, linked References and Concepts. Pass version to read one saved version's text instead.", LINEAGE, {"version": {"type": "integer", "minimum": 1}}, cli_flag_aliases=STORY_FLAG,
             operator_extra={"bucket": {"type": "string", "enum": ["day", "week", "none"]}}),
    _command("stories", "versions", STAFF, "story_versions", "List a Story's saved versions: who saved each, when, why and where it stood, without the text (read a version's text with stories_show and version).", LINEAGE, cli_flag_aliases=STORY_FLAG),
    _command("stories", "evidence", STAFF, "story_evidence", "Read the evidence linked to a Story.", LINEAGE, PAGE),
    _command("stories", "next", STAFF, "story_next", "Read where a Story stands in the procedure and the next step, briefly. Pass verbose for each step's role and status.", LINEAGE, {"verbose": {"type": "boolean"}}, cli_flag_aliases=STORY_FLAG),
    _command("assignments", "list", STAFF, "assignments_list", "List Assignments.", {"storyLineageId": STRING}, PAGE, operator_optional=("storyLineageId",),
             operator_extra={"queue": STRING, "status": STRING, "type": STRING, "section": STRING}),
    _command("assignments", "show", STAFF, "assignment_get", "Read an Assignment.", {"id": STRING}, cli_flag_aliases={"id": "assignment"}),
    _command("stories", "save-draft", STAFF, "story_save_draft", "Save a new immutable Story draft.",
             {**VERSION, "body": STRING, "reason": STRING}, {"frontMatter": {"type": "string"}}, writes="writes"),
    _command("references", "decide", STAFF, "reference_decide", "Accept or reject a Reference.",
             {**REVISION, "decision": {"type": "string", "enum": ["accept", "reject"]}}, {"note": STRING}, writes="writes"),
    _command("references", "set-stars", STAFF, "reference_star", "Rate a Reference with stars.", {**REVISION, "stars": STARS}, writes="writes"),
    _command("stories", "set-stars", STAFF, "story_star", "Rate a Story with stars.", {**REVISION, "stars": STARS}, cli_flag_aliases=STORY_FLAG,
             writes="dry-run", operator_extra={"dryRun": {"type": "boolean"}, "agent": STRING}, operator_optional=("expectedCurrentVersionId", "expectedRevision"),
             operator_rules={"stars": {"type": "integer", "minimum": 0, "maximum": 5}}),
    _command("reviews", "list", STAFF, "reviews_list", "List review requests.", {"subjectType": STRING, "subjectId": STRING},
             {"state": STRING, "mode": STRING, **PAGE}, operator_optional=("subjectType", "subjectId"), operator_extra={"raisedBy": STRING}),
    _command("reviews", "show", STAFF, "review_get", "Read a review request.", {"id": STRING}),
    _command("reviews", "answer", STAFF, "review_answer", "Answer a review request.",
             {"id": STRING, "expectedRevision": STRING, "decision": STRING}, {"feedback": STRING, "steer": STRING}, writes="writes",
             operator_optional=("expectedRevision",)),
    _command("stories", "request-publish", STAFF, "story_request_publish", "Request a person's approval to publish a Story.", VERSION, writes="writes"),
    _command("reader", "comment", READER, "reader_comment", "Comment on a subject under the site's reader policy.",
             {"subject": STRING, "body": STRING}, {"parent": STRING, "ratingContext": {"type": "object"}}, cli_available=False, writes="writes"),
    _command("reader", "submit", READER, "reader_submit", "Submit a link under the site's reader policy.",
             {"url": STRING, "title": STRING}, {"kind": STRING, "note": STRING}, cli_available=False, writes="writes"),
)

BY_TOOL_NAME = {command.tool_name: command for command in REGISTRY}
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


GENERATED_CLI_COMMANDS = tuple(command for command in REGISTRY if command.cli_available and not command.cli_native)
GENERATED_CLI_ROUTES = frozenset(command.route for command in GENERATED_CLI_COMMANDS)


# --- The papyrus grammar (PPY-b46a52) -------------------------------------------------------------------------------------------------------------
# One grammar, ``<group> [<sub-noun>] <verb> [<id>] [--flag value]``, served by the hosted ``papyrus`` and ``papyrus_write`` tools. Each verb runs one
# registered command; the named tools and the CLI routes above are unchanged, and a verb is offered only where its named tool is.

EDITORIAL, SYSTEM_READ, OPERATOR_WRITE = "editorial", "system-read", "operator-write"
JOBS = ("Daily & Discovery", "Editorial & Visuals", "Automation", "Knowledge & Distribution", "System & Navigation")


@dataclass(frozen=True)
class Group:
    name: str
    job: str
    summary: str
    stages: tuple[str, ...]
    sub_nouns: dict[str, str] = field(default_factory=dict)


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
        return "read" if self.command.writes == "reads" else "write"

    def flag_name(self, argument: str) -> str:
        """The flag spelling (without dashes) for a tool argument."""
        return self.flags.get(argument, option_name(argument))

    def flag_spellings(self) -> dict[str, str]:
        """Every flag the verb accepts, spelled without dashes, mapped to the tool argument it fills: the schema's arguments minus the positionals and fixed
        values, plus each positional's label (``--id``)."""
        positional = {item.name for item in self.positionals}
        result = {self.flag_name(name): name for name in self.command.schema_for(False)["properties"] if name not in positional and name not in self.fixed}
        result.update({item.label: item.name for item in self.positionals})
        return result


REV_FLAGS = {"expectedCurrentVersionId": "version-id", "expectedRevision": "revision"}
ID = Positional("lineageId", "id")
RID = Positional("id", "id")
QUERY = Positional("query", "query", variadic=True)

PAGE_HELP = "--limit sets how many results to return (1 to 100); pass --next-token from the previous page to continue."
STALE = "Quote the --version-id and --revision that show printed for it; a stale pair is refused as a stale revision, so read the record again and retry."

# One module per group under papyrus_content/grammar; a new group is a new file and one line here. The order is the display order of Layer 1 within a job.
from .grammar import references as _references, reviews as _reviews, stories as _stories, assignments as _assignments, knowledge as _knowledge  # noqa: E402

_GROUP_MODULES = (_references, _reviews, _stories, _assignments, _knowledge)
GROUPS: tuple[Group, ...] = tuple(module.GROUP for module in _GROUP_MODULES)
GRAMMAR: tuple[Verb, ...] = tuple(verb for module in _GROUP_MODULES for verb in module.VERBS)

GROUPS_BY_NAME = {group.name: group for group in GROUPS}
BY_PATH = {verb.path: verb for verb in GRAMMAR}
VERBS_BY_ROUTE: dict[str, tuple[Verb, ...]] = {}
for _verb in GRAMMAR:
    VERBS_BY_ROUTE[_verb.route] = (*VERBS_BY_ROUTE.get(_verb.route, ()), _verb)
