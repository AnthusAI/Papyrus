import inspect
import re

import pytest

from . import cli
from .command_registry import (
    BY_ROUTE,
    GRAMMAR,
    COMMANDS_THAT_ARE_NOT_OPERATOR_COMMANDS,
    GENERATED_CLI_ROUTES,
    READER_TOOLS,
    REGISTRY,
    STAFF_COMMAND_WORDS,
    argument_name,
    option_name,
)
from .command_runner import Principal, StaffReads
from .mcp_tools import list_tools
from .registered_commands import arguments_from_options, run_registered_command

STAFF_PRINCIPAL = Principal("staff", "someone", is_agent=True)
READER_PRINCIPAL = Principal("reader", "someone", site_subject="reader-1")


def tool_names_the_service_lists(principal, **adapters):
    return {tool["name"] for tool in list_tools(principal, **adapters)}


def test_the_tool_list_is_the_two_papyrus_tools_for_staff_and_the_reader_tools_for_readers():
    staff = StaffReads(client=object())
    assert [tool["name"] for tool in list_tools(STAFF_PRINCIPAL, staff=staff)] == ["papyrus", "papyrus_write"]
    assert tool_names_the_service_lists(READER_PRINCIPAL, reader=lambda event: {}) == set(READER_TOOLS) == {"reader_comment", "reader_submit"}
    assert tool_names_the_service_lists(READER_PRINCIPAL) == set()


def test_each_reader_tool_carries_the_registry_description_and_schema():
    for tool in list_tools(READER_PRINCIPAL, reader=lambda event: {}):
        command = READER_TOOLS[tool["name"]]
        assert tool["description"].startswith(command.description) and "X-Papyrus-Provenance" in tool["description"]
        schema = tool["inputSchema"]
        assert {**schema, "properties": {k: v for k, v in schema["properties"].items() if k != "provenance"}} == command.input_schema
        assert schema["properties"]["provenance"]["type"] == "object"


def test_every_handler_method_on_the_staff_adapter_is_a_registered_command():
    registered_handlers = {command.handler for command in REGISTRY if command.audience == "staff"}
    public_handlers = {
        name
        for name, member in inspect.getmembers(StaffReads, predicate=inspect.isfunction)
        if not name.startswith("_") and list(inspect.signature(member).parameters)[1:2] == ["principal"]
    }
    assert public_handlers == registered_handlers


def test_every_registered_staff_command_is_offered_by_the_adapter():
    assert STAFF_COMMAND_WORDS == StaffReads.available_commands
    assert {verb.route for verb in GRAMMAR if verb.route and verb.command.audience == "staff"} == {command.route for command in REGISTRY if command.audience == "staff"}


def test_routes_are_unique_and_reader_tool_names_are_valid():
    assert len({command.route for command in REGISTRY}) == len(REGISTRY)
    for name in READER_TOOLS:
        assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name), name
    for command in REGISTRY:
        assert BY_ROUTE[command.route] is command


def test_no_staff_command_is_a_named_tool():
    import dataclasses

    assert not {"named_tool", "tool_name"} & {field.name for field in dataclasses.fields(REGISTRY[0])} and not hasattr(REGISTRY[0], "tool_name")
    names = tool_names_the_service_lists(STAFF_PRINCIPAL, staff=StaffReads(client=object()))
    assert names == {"papyrus", "papyrus_write"} and not any(f"{command.group}_{command.command}" in names for command in REGISTRY)


def test_every_gating_word_is_a_grammar_verb():
    from . import hosted_commands as hosted
    from .command_registry import BY_PATH
    from .mcp_tools import VIEW_COMMAND_WORDS

    words = {verb.words for verb in GRAMMAR}
    sets = {f"hosted_commands.{name}": value for name, value in vars(hosted).items() if name.isupper() and isinstance(value, frozenset)}
    sets.update({"StaffReads._STEP_COMMANDS": set(StaffReads._STEP_COMMANDS.values()), "VIEW_COMMAND_WORDS": set(VIEW_COMMAND_WORDS), "STAFF_COMMAND_WORDS": STAFF_COMMAND_WORDS})
    assert sets["hosted_commands.HOSTED_UNAVAILABLE_COMMANDS"] and sets["hosted_commands.VISUAL_COMMANDS"] and sets["hosted_commands.SYSTEM_READ_COMMANDS"]
    for name, found in sets.items():
        assert found <= words, (name, sorted(found - words))
    assert all(tuple(phrase.split()) in BY_PATH for found in hosted.ALL_SETS for phrase in found)


def test_every_registered_operator_command_is_a_cli_command():
    from papyrus.operator.help_dispatch import route_tree

    tree = route_tree()
    from .command_registry import BY_PATH, GRAMMAR_CLI_ROUTES

    for command in REGISTRY:
        if command.route in COMMANDS_THAT_ARE_NOT_OPERATOR_COMMANDS:
            continue
        if command.route in GRAMMAR_CLI_ROUTES:   # a migrated group's commands are grammar verbs, not routes of the old dispatch
            assert any(verb.route == command.route for verb in BY_PATH.values())
            continue
        assert command.command in tree.get(command.group, {}), f"{command.route} is an MCP tool with no CLI command"


def test_the_only_commands_without_a_cli_route_are_the_reader_commands():
    assert COMMANDS_THAT_ARE_NOT_OPERATOR_COMMANDS == {"reader:comment", "reader:submit"}


def test_a_command_without_a_native_cli_implementation_is_run_through_the_registry(monkeypatch):
    ran = []
    monkeypatch.setattr(cli, "run_registered_command", lambda route, flags: ran.append((route, flags)))
    for route in sorted(GENERATED_CLI_ROUTES):
        group, command = route.split(":", 1)
        cli.dispatch(group, command, ["--example", "value"])
    assert [route for route, _ in ran] == sorted(GENERATED_CLI_ROUTES)
    from .command_registry import GRAMMAR_CLI_ROUTES

    assert GENERATED_CLI_ROUTES == {command.route for command in REGISTRY if command.cli_available and not command.cli_native and command.route not in GRAMMAR_CLI_ROUTES}


def test_every_tool_argument_is_a_cli_option_and_back():
    for command in REGISTRY:
        for name in {**command.required, **command.optional}:
            assert argument_name(option_name(name)) == name


@pytest.mark.parametrize("command", [command for command in REGISTRY if command.cli_available and not command.cli_native], ids=lambda command: command.route)
def test_cli_options_become_the_same_arguments_the_tool_takes(command):
    options = {}
    expected = {}
    for name, rule in {**command.required, **command.optional}.items():
        value = {"integer": "3", "number": "0.5", "object": '{"a": 1}', "boolean": "true"}.get(rule["type"], rule.get("enum", ["text"])[0])
        options[option_name(name)] = value
        expected[name] = {"integer": 3, "number": 0.5, "object": {"a": 1}, "boolean": True}.get(rule["type"], value)
    assert arguments_from_options(command, options) == expected


def test_a_missing_required_option_and_an_unknown_option_are_refused():
    command = BY_ROUTE["references:approve"]
    with pytest.raises(ValueError, match="Missing required option"):
        arguments_from_options(command, {})
    with pytest.raises(ValueError, match="Unknown option"):
        arguments_from_options(command, {"nonsense": "x"})


def test_running_a_registered_command_calls_the_tool_the_mcp_service_calls(monkeypatch, capsys):
    calls = []

    class RecordingStaff:
        available_commands = frozenset({"stories evidence list"})

        def __init__(self, client):
            pass

        def story_evidence_list(self, principal, **arguments):
            calls.append(arguments)
            return {"evidence": []}

    import papyrus_content.graphql_authoring as graphql_authoring
    import papyrus_content.command_runner as command_runner

    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda *a, **k: (object(), {}))
    monkeypatch.setattr(command_runner, "StaffReads", RecordingStaff)
    run_registered_command("stories:evidence-list", ["--lineage-id", "story-1", "--limit", "5"])
    assert calls == [{"lineageId": "story-1", "limit": 5}]
    assert '"evidence"' in capsys.readouterr().out


def test_the_stories_commands_have_no_cli_flag_aliases_because_the_group_runs_through_the_grammar():
    assert not [command.route for command in REGISTRY if command.group == "stories" and command.cli_flag_aliases]


def test_story_next_gives_every_principal_the_procedure_and_the_commands_that_do_each_step(monkeypatch):
    from . import newsroom_process

    monkeypatch.setattr(newsroom_process, "procedure_of", lambda client: newsroom_process.DEFAULT_PROCEDURE)   # this site saved no procedure of its own
    class CurrentVersionOnlyStaff(StaffReads):
        def _story_versions(self, lineage_id):
            return [{"id": f"{lineage_id}-v1", "versionState": "current", "versionNumber": 1, "stage": "idea", "bodyMarkus": "", "metadata": "{}", "updatedAt": "2026-12-07T10:00:00Z"}]

        def _story_checklist(self, lineage_id):
            return []

    staff = CurrentVersionOnlyStaff(client=object())
    operator = Principal("staff", "cli", is_operator=True)
    assert staff.story_procedure_show(operator, lineageId="story-1") == staff.story_procedure_show(STAFF_PRINCIPAL, lineageId="story-1")
    view = staff.story_procedure_show(STAFF_PRINCIPAL, lineageId="story-1")
    assert view["procedure"]["versionId"] and "suggest" not in view   # the commands to run are hints (data/hints/stories.yaml)
    assert all(step["command"] is None or step["command"].startswith("stories ") for step in view["procedure"]["steps"])


def _illustration_view(monkeypatch, item_type, client):
    from . import newsroom_process

    monkeypatch.setattr(newsroom_process, "procedure_of", lambda c: newsroom_process.DEFAULT_PROCEDURE)

    class Staff(StaffReads):
        def _story_versions(self, lineage_id):
            return [{"id": f"{lineage_id}-v1", "versionState": "current", "versionNumber": 1, "stage": "review", "type": item_type, "bodyMarkus": "text", "metadata": "{}", "updatedAt": "2026-12-07T10:00:00Z"}]

        def _story_checklist(self, lineage_id):   # the item the checklist made while the type was not yet chosen: open
            return [{"stepKey": "illustration", "state": "open", "stepOrder": 6}]

    view = Staff(client=client).story_procedure_show(STAFF_PRINCIPAL, lineageId="story-1")["procedure"]
    return next(step for step in view["steps"] if step["key"] == "illustration"), view


class NoMediaReads:
    """A client that can read nothing (the hosted connector's role cannot read a Story's media)."""

    def list_by_index(self, *_):
        raise PermissionError("no media reads")

    def get_record(self, *_):
        raise PermissionError("no reads")


def test_a_story_type_that_needs_no_cover_reads_not_applicable_where_the_media_cannot_be_read(monkeypatch):
    """PPY-79a510: the hosted ``stories procedure show`` built no cover facts, so the step read unknown, required and blocking while the command line said not applicable."""
    step, view = _illustration_view(monkeypatch, "release", NoMediaReads())
    assert step["state"] == "not_applicable"
    assert "illustration" not in [row["key"] for row in view["openSteps"]]


def test_a_story_type_that_needs_a_cover_still_reads_open_until_the_cover_is_read(monkeypatch):
    step, view = _illustration_view(monkeypatch, "article", NoMediaReads())
    assert step["state"] == "not_done"
    assert "illustration" in [row["key"] for row in view["openSteps"]]


def test_the_command_line_runs_every_registered_command_as_the_operator(monkeypatch):
    seen = []

    class RecordingStaff:
        available_commands = frozenset({"stories versions list"})

        def __init__(self, client):
            pass

        def story_versions_list(self, principal, **arguments):
            seen.append(principal.is_operator)
            return {"versions": []}

    import papyrus_content.graphql_authoring as graphql_authoring
    import papyrus_content.command_runner as command_runner

    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda *a, **k: (object(), {}))
    monkeypatch.setattr(command_runner, "StaffReads", RecordingStaff)
    run_registered_command("stories:versions-list", ["--lineage-id", "story-1"])
    assert seen == [True]
    assert STAFF_PRINCIPAL.is_operator is False


def test_set_stars_always_needs_the_version_and_revision_and_a_rating_from_1_to_5():
    from .command_runner import run_command

    staff = StaffReads(client=object())
    for principal in (STAFF_PRINCIPAL, Principal("staff", "cli", is_operator=True)):
        with pytest.raises(ValueError, match="Invalid argument|Missing required|Unknown argument"):
            run_command(principal, "stories set-rating", {"lineageId": "story-1", "stars": 3}, staff=staff)
        with pytest.raises(ValueError, match="0 to 5|1 to 5|Invalid argument"):
            run_command(principal, "stories set-rating", {"lineageId": "story-1", "stars": 0, "expectedCurrentVersionId": "story-1-v1", "expectedRevision": "[]"}, staff=staff)


def test_a_rating_dry_run_checks_the_revision_and_sends_nothing():
    from .command_runner import StaleRevision, run_command

    class Site(StaffReads):
        def _story_current(self, principal, *, lineageId):
            return {"story": {"id": "story-1-v1", "revision": '["t",null]', "starRating": 2}}

    sent = []
    staff = Site(client=type("Client", (), {"graphql": lambda self, *a, **k: sent.append(a) or {}})())
    answer = run_command(STAFF_PRINCIPAL, "stories set-rating", {"lineageId": "story-1", "stars": 4, "expectedCurrentVersionId": "story-1-v1", "expectedRevision": '["t",null]', "dryRun": True}, staff=staff)
    assert answer == {"lineageId": "story-1", "previous": 2, "stars": 4, "applied": False} and not sent
    with pytest.raises(StaleRevision):
        run_command(STAFF_PRINCIPAL, "stories set-rating", {"lineageId": "story-1", "stars": 4, "expectedCurrentVersionId": "story-1-v2", "expectedRevision": '["t",null]', "dryRun": True}, staff=staff)


def test_assignments_list_is_story_scoped_for_an_external_principal_and_wide_for_the_operator(monkeypatch):
    from .command_runner import run_command

    with pytest.raises(ValueError, match="Missing required"):
        run_command(STAFF_PRINCIPAL, "assignments list", {}, staff=StaffReads(client=object()))
    with pytest.raises(ValueError, match="Missing required"):
        run_command(STAFF_PRINCIPAL, "assignments list", {"status": "open"}, staff=StaffReads(client=object()))

    import papyrus_content.assignments_commands as assignments_commands

    asked = []
    monkeypatch.setattr(assignments_commands, "operator_assignments_list", lambda client, **filters: asked.append(filters) or {"assignments": []})
    operator = Principal("staff", "cli", is_operator=True)
    assert run_command(operator, "assignments list", {"queue": "q", "status": "open"}, staff=StaffReads(client=object())) == {"assignments": []}
    assert asked == [{"queue": "q", "status": "open", "assignment_type": None, "section": None}]


def test_every_principal_lists_the_sites_reviews_and_only_the_operator_narrows_by_who_raised_them(monkeypatch):
    from .command_runner import run_command

    import papyrus_content.review_requests as review_requests

    staff = StaffReads(client=object())
    monkeypatch.setattr(review_requests, "rows_in_state", lambda client, state: [])
    assert run_command(STAFF_PRINCIPAL, "reviews list", {}, staff=staff) == {"reviews": [], "nextToken": None}
    with pytest.raises(ValueError, match="Missing required"):
        run_command(STAFF_PRINCIPAL, "reviews list", {"subjectId": "s"}, staff=staff)
    with pytest.raises(ValueError, match="Invalid argument|Missing required|Unknown argument"):
        run_command(STAFF_PRINCIPAL, "reviews list", {"subjectType": "story", "subjectId": "s", "raisedBy": "someone"}, staff=staff)
    with pytest.raises(ValueError, match="Invalid argument|Missing required|Unknown argument"):
        run_command(STAFF_PRINCIPAL, "reviews answer", {"id": "r", "decision": "approve"}, staff=staff)

    asked = []
    monkeypatch.setattr(review_requests, "operator_reviews_list", lambda client, **filters: asked.append(filters) or {"reviews": []})
    operator = Principal("staff", "cli", is_operator=True)
    assert run_command(operator, "reviews list", {"raisedBy": "idea-pipeline", "state": "open"}, staff=staff) == {"reviews": []}
    assert asked == [{"state": "open", "mode": None, "raised_by": "idea-pipeline", "subject_type": None, "subject_id": None}]


def test_story_show_gives_every_principal_the_card_with_signals_and_schedule_and_the_operator_the_newsroom_rows(monkeypatch):
    import papyrus_content.story_commands as story_commands
    from .command_runner import run_command

    monkeypatch.setattr(story_commands, "operator_story_show", lambda client, lineage_id, bucket: {"lineageId": lineage_id, "bucket": bucket})

    class CurrentVersionOnlyStaff(StaffReads):
        def _story_versions(self, lineage_id):
            return [{"id": f"{lineage_id}-v1", "versionState": "current", "versionNumber": 1}]

        def _story_links(self, lineage_id):
            return {"links": None}

        def _story_schedule(self, lineage_id):
            return {"schedule": []}

    staff = CurrentVersionOnlyStaff(client=object())
    operator = Principal("staff", "cli", is_operator=True)
    assert run_command(operator, "stories show", {"lineageId": "story-1", "bucket": "week"}, staff=staff)["newsroom"] == {"lineageId": "story-1", "bucket": "week"}
    card = run_command(STAFF_PRINCIPAL, "stories show", {"lineageId": "story-1", "bucket": "week"}, staff=staff)
    assert card["story"]["id"] == "story-1-v1" and card["signals"]["bucket"] == "undated" and card["schedule"] == [] and "newsroom" not in card


NAMED_EXCEPTIONS_TO_THE_SHARED_HANDLER = {
    "reader:comment": "reader steering is MCP-only: the reader is a site visitor, never the operator CLI",
    "reader:submit": "reader steering is MCP-only: the reader is a site visitor, never the operator CLI",
}


def test_the_commands_that_do_not_run_through_the_shared_handler_are_the_named_exceptions():
    from .command_registry import CLI_NATIVE_ROUTES_OUTSIDE_THE_REGISTRY_SCHEMA

    outside_the_shared_handler = CLI_NATIVE_ROUTES_OUTSIDE_THE_REGISTRY_SCHEMA | COMMANDS_THAT_ARE_NOT_OPERATOR_COMMANDS
    assert outside_the_shared_handler == set(NAMED_EXCEPTIONS_TO_THE_SHARED_HANDLER)
    assert all(NAMED_EXCEPTIONS_TO_THE_SHARED_HANDLER.values())


def test_no_mcp_tool_is_defined_outside_the_registry():
    from pathlib import Path

    source_root = Path(__file__).resolve().parent
    defining_tools = set()
    for path in source_root.rglob("*.py"):
        relative = path.relative_to(source_root).as_posix()
        if relative.endswith("_test.py") or relative.startswith("test_") or relative in {"mcp_tools.py", "command_registry.py"}:
            continue
        text = path.read_text()
        if re.search(r"^def (\w+_tools|call_\w+_tool)\(", text, re.MULTILINE) or '"inputSchema"' in text:
            defining_tools.add(relative)
    assert defining_tools == set(), sorted(defining_tools)


# --- the papyrus grammar (PPY-b46a52) ---------------------------------------------------------------------------------------------------------------

NEW_NAMES = {
    "references:search": ["references search"], "references:show": ["references show"],
    "knowledge:concepts-search": ["knowledge concepts search"], "knowledge:concepts-show": ["knowledge concepts show"],
    "stories:search": ["stories search"], "stories:show": ["stories show"], "stories:versions-list": ["stories versions list"],
    "stories:evidence-list": ["stories evidence list"], "stories:procedure-show": ["stories procedure show"],
    "assignments:list": ["assignments list"], "assignments:show": ["assignments show"],
    "stories:save-revision": ["stories save-revision"], "references:approve": ["references approve"], "references:reject": ["references reject"],
    "references:set-rating": ["references set-rating"], "stories:set-rating": ["stories set-rating"],
    "reviews:list": ["reviews list"], "reviews:show": ["reviews show"], "reviews:answer": ["reviews answer"],
    "stories:request-publish": ["stories request-publish"],
    "today:show": ["today"], "sites:list": ["sites list"],
    # --- references and knowledge (PPY-617c64, PPY-08bb30) ---
    "references:text-show": ["references text show"], "references:create": ["references create"], "references:clear-rating": ["references clear-rating"],
    "references:set-section": ["references set-section"], "references:concepts-link": ["references concepts link"], "references:concepts-unlink": ["references concepts unlink"],
    "knowledge:proposals-list": ["knowledge proposals list"], "knowledge:proposals-show": ["knowledge proposals show"],
    "knowledge:proposals-approve": ["knowledge proposals approve"], "knowledge:proposals-reject": ["knowledge proposals reject"],
    "knowledge:related-list": ["knowledge related list"], "knowledge:concepts-adopt": ["knowledge concepts adopt"], "knowledge:concepts-merge": ["knowledge concepts merge"],
    "knowledge:sections-list": ["knowledge sections list"], "knowledge:sections-show": ["knowledge sections show"], "knowledge:sections-create": ["knowledge sections create"],
    "knowledge:relations-list": ["knowledge relations list"],
    # --- end references and knowledge ---
    # --- images, figures, guidelines and system (PPY-9ee137, PPY-7f1d9e) ---
    "images:capabilities-show": ["images capabilities show"], "images:prompt-preview": ["images prompt preview"], "images:generate": ["images generate"],
    "images:candidates-list": ["images candidates list"], "images:candidates-show": ["images candidates show"], "images:candidates-select": ["images candidates select"],
    "images:apply": ["images apply"], "images:unapply": ["images unapply"], "images:candidates-discard": ["images candidates discard"], "images:style-resolve": ["images style resolve"], "images:style-create": ["images style create"],
    "images:examples-create": ["images examples create"], "images:examples-delete": ["images examples delete"], "images:pictures-create": ["images pictures create"],
    "images:uploads-create": ["images uploads create"], "images:candidates-create": ["images candidates create"],
    "figures:check": ["figures check"], "figures:rules-show": ["figures rules show"], "figures:primitives-show": ["figures primitives show"], "figures:design-show": ["figures design show"], "figures:render": ["figures render"],
    "figures:directive-show": ["figures directive show"], "figures:variants-create": ["figures variants create"], "figures:variants-save-revision": ["figures variants save-revision"],
    "guidelines:show": ["guidelines show"], "guidelines:resolve": ["guidelines resolve"], "guidelines:versions-list": ["guidelines versions list"], "guidelines:versions-diff": ["guidelines versions diff"],
    "guidelines:save-revision": ["guidelines save-revision"], "guidelines:drafts-check": ["guidelines drafts check"], "guidelines:checks-run": ["guidelines checks run"],
    "guidelines:rewrites-suggest": ["guidelines rewrites suggest"], "guidelines:versions-check": ["guidelines versions check"], "guidelines:languages-list": ["guidelines languages list"],
    "guidelines:set-languages": ["guidelines set-languages"], "guidelines:files-check": ["guidelines files check"], "guidelines:files-diff": ["guidelines files diff"],
    "guidelines:files-save-revision": ["guidelines files save-revision"], "guidelines:files-export": ["guidelines files export"],
    "system:deployments-show": ["system deployments show"], "system:costs-show": ["system costs show"], "system:corpora-show": ["system corpora show"],
    "system:config-show": ["system config show"],
    "stories:list": ["stories list"], "references:list": ["references list"],   # ranked discovery (PPY-388a28)
    "stories:rating-suggest": ["stories rating suggest"], "stories:rating-confirm": ["stories rating confirm"],   # the old ratings group (PPY-e509d3)
    "stories:create": ["stories create"], "stories:update": ["stories update"], "stories:save-revision-from-files": ["stories save-revision-from-files"],
    "stories:set-stage": ["stories set-stage"], "stories:steps-complete": ["stories steps complete"], "stories:localizations-create": ["stories localizations create"],
    "stories:localizations-list": ["stories localizations list"], "stories:references-link": ["stories references link"],
    "stories:references-unlink": ["stories references unlink"], "stories:concepts-link": ["stories concepts link"], "stories:concepts-unlink": ["stories concepts unlink"],
    "stories:related-link": ["stories related link"], "stories:related-unlink": ["stories related unlink"], "stories:schedule": ["stories schedule"],
    "stories:history-suppress": ["stories history suppress"],
    "stories:clear-schedule": ["stories clear-schedule"], "stories:publish": ["stories publish"], "stories:unpublish": ["stories unpublish"],
    "stories:page-refresh": ["stories page refresh"], "stories:page-status": ["stories page status"], "stories:spike": ["stories spike"], "stories:retire": ["stories retire"], "stories:delete": ["stories delete"],
    "stories:clear-rating": ["stories clear-rating"],
    "stories:notes-create": ["stories notes create"], "stories:links-suggest": ["stories links suggest"], "stories:scheduled-list": ["stories scheduled list"],   # the stories operator commands
    "stories:times-suggest": ["stories times suggest"],
    # --- references, knowledge and editorial operator commands (legacy-routes slice) ---
    "references:related-link": ["references related link"], "guidelines:context-show": ["guidelines context show"],
    # --- end references, knowledge and editorial operator commands ---
}
# PPY-50ce3b: the automation and distribution commands are each named by their route's own words



def test_every_staff_command_has_a_grammar_verb_and_reader_commands_have_none():
    from .command_registry import GRAMMAR, VERBS_BY_ROUTE

    assert {command.route for command in REGISTRY if command.audience == "staff"} == set(VERBS_BY_ROUTE)
    assert not {"reader:comment", "reader:submit"} & set(VERBS_BY_ROUTE)
    assert len(GRAMMAR) == len({verb.path for verb in GRAMMAR})


def test_the_new_name_table():
    from .command_registry import VERBS_BY_ROUTE

    assert {route: [verb.words for verb in VERBS_BY_ROUTE[route]] for route in NEW_NAMES} == NEW_NAMES


def test_grammar_words_are_unique_plain_english_and_use_declared_groups_stages_and_sub_nouns():
    from .command_registry import BY_PATH, GRAMMAR, GROUPS, GROUPS_BY_NAME, JOBS

    assert len(BY_PATH) == len(GRAMMAR)
    assert len({group.name for group in GROUPS}) == len(GROUPS) and all(group.job in JOBS for group in GROUPS)
    for group in GROUPS:
        assert len(group.summary) <= 72 and re.fullmatch(r"[a-z]+", group.name)
    for verb in GRAMMAR:
        group = GROUPS_BY_NAME[verb.noun]
        assert all(re.fullmatch(r"[a-z]+(-[a-z]+)*", word) for word in verb.path), verb.words
        assert verb.stage in group.stages and (verb.sub_noun == "" or verb.sub_noun in group.sub_nouns)
        assert len(verb.summary) <= 72 and verb.examples


def test_lane_and_access_are_consistent_and_every_verb_in_step_a_is_editorial():
    from .command_registry import CLI_ANY, EDITORIAL, GRAMMAR, OPERATOR_WRITE, SYSTEM_READ

    for verb in GRAMMAR:
        if verb.cli_function:   # a command-line command wraps an old function: it has no registered command and declares whether it writes
            assert verb.lane in (OPERATOR_WRITE, CLI_ANY) and verb.route == "" and isinstance(verb.writes, bool) and verb.access == ("write" if verb.writes else "read"), verb.words
            continue
        assert verb.lane in (EDITORIAL, OPERATOR_WRITE, SYSTEM_READ)   # knowledge concepts merge is an operator write; a system read is for the site's admin group
        assert verb.lane != SYSTEM_READ or (verb.noun == "system" and verb.access == "read")
        assert verb.access == ("read" if verb.command.writes == "reads" else "write")
    assert {verb.words for verb in GRAMMAR if verb.lane == OPERATOR_WRITE and not verb.cli_function} == set()   # a merge and a kind change are an editor's, on a signed-in session or with AWS credentials
    writes = {verb.words for verb in GRAMMAR if verb.access == "write" and not verb.cli_function}
    assert writes >= {
        "stories save-revision", "references approve", "references reject", "references set-rating", "stories set-rating", "reviews answer", "stories request-publish",
        "references create", "references clear-rating", "references set-section", "references concepts link", "references concepts unlink", "references related link",
        "knowledge proposals approve", "knowledge proposals reject", "knowledge concepts adopt", "knowledge concepts merge", "knowledge sections create",
        "images generate", "images candidates select", "images apply", "images candidates discard", "images examples create", "images examples delete", "images pictures create",
        "figures variants create", "figures variants save-revision", "guidelines save-revision", "guidelines versions check", "guidelines set-languages", "guidelines files save-revision",
        "stories save-revision-from-files", "stories clear-rating", "stories create", "stories update", "stories set-stage", "stories steps complete", "stories localizations create",
        "stories references link", "stories references unlink", "stories concepts link", "stories concepts unlink", "stories related link", "stories related unlink",
        "stories schedule", "stories clear-schedule", "stories publish", "stories unpublish", "stories page refresh", "stories spike", "stories retire", "stories delete",
    }
    assert {"assignments create", "procedures run", "procedures wake", "procedures pause", "announcements release", "announcements set-budget", "announcements settings update"} <= writes
    assert not {"procedures list", "procedures runs show", "monitors list", "announcements scheduled list", "announcements budget show", "reviews list"} & writes


def test_every_tool_argument_is_a_positional_a_fixed_value_or_exactly_one_flag():
    from .command_registry import GRAMMAR

    for verb in GRAMMAR:
        if verb.cli_function:   # the words after a command-line command are not parsed here
            continue
        properties = verb.command.schema_for(False)["properties"]
        flags = verb.flag_spellings()
        positional = {item.name for item in verb.positionals}
        for name in properties:
            owners = (name in positional) + (name in verb.fixed) + sum(1 for target in flags.values() if target == name and name not in positional)
            assert owners == 1, (verb.words, name)
        for name in verb.required:
            assert name in properties
        assert set(verb.fixed) <= set(properties)
        assert len(set(flags)) == len(flags)


def test_help_and_summaries_use_the_new_vocabulary():
    from .command_registry import GRAMMAR

    for verb in GRAMMAR:
        for text in (verb.summary, verb.help):
            assert not re.search(r"\b(?!based_on\b|not_applicable\b|see_also\b)[a-z]+_[a-z-]+\b", text), (verb.words, text)   # based_on, not_applicable and see_also are values a flag takes
            assert not re.search(r"\b[a-z]+[A-Z]\w*\b", text), (verb.words, text)


def test_every_example_guide_and_skill_command_parses():
    from importlib import resources

    from .command_grammar import CommandLineError, Run, parse_command, tokenize
    from .command_registry import GRAMMAR

    def parses(line, body=None, cli=False):
        try:
            return parse_command(tokenize(line), body=body, cli=cli)
        except CommandLineError:
            try:
                return parse_command(tokenize(line), body="Text", cli=cli)
            except CommandLineError:
                return parse_command(tokenize(line), body=body, cli=True)

    for verb in (verb for verb in GRAMMAR if not verb.cli_function):   # a CLI-only operator verb passes its flags through unparsed
        for example in verb.examples:
            parsed = parses(example, "Text" if verb.body else None, cli=bool(verb.cli_function or verb.cli_flags))
            assert isinstance(parsed, Run) and parsed.verb is verb, example
    data = resources.files("papyrus_content").joinpath("data")
    from .skills import SKILLS_DIRECTORY

    texts = [entry.read_text(encoding="utf-8") for entry in data.joinpath("guides").iterdir()] + [file.read_text(encoding="utf-8") for file in sorted(SKILLS_DIRECTORY.glob("*/SKILL.md"))]
    fenced = [line.split("  # ")[0] for text in texts for block in re.findall(r"```\n(.*?)```", text, re.S) for line in block.splitlines() if line.startswith("papyrus ")]   # a trailing comment, "# (command line only)", is not part of the command
    assert len(fenced) >= 15
    for line in fenced:
        parsed = parses(line, "Text" if "save-revision" in line else None)
        assert isinstance(parsed, Run) or parsed is not None, line


def test_every_packaged_skill_names_its_folder_describes_itself_and_has_an_audience():
    from .skills import AUDIENCES, SKILLS_DIRECTORY, front_matter, skill_names

    assert len(skill_names()) >= 18
    for folder in SKILLS_DIRECTORY.iterdir():
        assert (folder / "SKILL.md").is_file(), folder
        meta = front_matter(folder.name)
        assert meta["name"] == folder.name, folder.name
        assert str(meta["description"]).strip(), folder.name
        assert meta["metadata"]["audience"] in AUDIENCES, folder.name


def test_every_packaged_skill_teaches_only_commands_that_exist_and_an_editor_skill_only_editorial_ones():
    from .skills import SKILLS_DIRECTORY, skill_names, skill_problems, skill_summary

    problems = []
    for name in skill_names():
        audience = skill_summary(name)["audience"]
        for file in sorted(SKILLS_DIRECTORY.joinpath(name).rglob("*.md")):
            problems += skill_problems(name, audience, file.read_text(encoding="utf-8"))
    assert problems == []


def test_every_editor_skill_is_linked_from_the_repository_skills_folder_into_the_package():
    from pathlib import Path

    from .skills import SKILLS_DIRECTORY, list_skills

    linked = Path(__file__).resolve().parents[2] / ".agents" / "skills"
    for item in list_skills({"editor"}):
        if item["name"] == "papyrus":
            continue
        link = linked / item["name"]
        assert link.is_symlink() and link.resolve() == (SKILLS_DIRECTORY / item["name"]).resolve(), item["name"]


def test_skill_directory_answers_with_the_folder_and_refuses_an_unknown_or_path_like_name():
    import pytest

    from .skills import SKILLS_DIRECTORY, UnknownSkill, skill_directory

    assert skill_directory("citation-check") == SKILLS_DIRECTORY / "citation-check"
    for name in ("no-such-skill", "../skills", "citation-check/../figures", ""):
        with pytest.raises(UnknownSkill):
            skill_directory(name)


# --- automation and distribution (PPY-50ce3b) ---------------------------------------------------------------------------------------------------


# --- end references, knowledge and editorial operator commands ---



def test_operator_verbs_name_an_importable_function():
    import importlib

    from .command_registry import GRAMMAR

    wrapped = [verb for verb in GRAMMAR if verb.cli_function]
    assert len(wrapped) >= 60
    for verb in wrapped:
        module, _, name = verb.cli_function.partition(":")
        target = module if module.startswith(("papyrus_content.", "papyrus.")) else f"papyrus_content.{module}"
        assert callable(getattr(importlib.import_module(target), name)), verb.words





# --- images, figures, guidelines and system (PPY-9ee137, PPY-7f1d9e) -------------------------------------------------------------------------------

def test_the_images_figures_guidelines_and_system_groups_are_in_the_grammar():
    from .command_registry import GRAMMAR

    assert {verb.noun for verb in GRAMMAR} >= {"images", "figures", "guidelines", "system"}


def test_every_built_image_and_guideline_operation_has_one_verb_and_unbuilt_ones_none():
    from .command_registry import BY_PATH
    from .images.apply_door import APPLY_OPERATIONS
    from .images.generation_binding import OPERATION_METHODS, UPLOAD_METHODS
    from .images.operations import OPERATIONS
    from .images.profile_handlers import PROFILE_HANDLERS

    built = {item.name for item in OPERATIONS if item.group in ("images", "guidelines")
             and (item.name in PROFILE_HANDLERS or item.name in OPERATION_METHODS or item.name in UPLOAD_METHODS or item.name in APPLY_OPERATIONS or item.group == "guidelines")}
    unbuilt = {item.name for item in OPERATIONS if item.group == "images"} - built
    assert unbuilt == {"image_brief_draft", "image_search", "image_list", "image_retry", "image_iterate", "image_review", "image_review_queue"}
    # The verb each built operation runs: image_profile_get/diff/save/history are guidelines show/diff/save-version/list-versions with --kind image.
    VERB_OF = {"image_capabilities": "images capabilities show", "image_prompt_preview": "images prompt preview", "image_generate": "images generate",
               "image_round_get": "images candidates list", "image_candidate_get": "images candidates show", "image_select": "images candidates select", "image_apply": "images apply", "image_unapply": "images unapply",
               "image_discard": "images candidates discard", "image_upload_create": "images uploads create", "image_candidate_add": "images candidates create",
               "image_figure_add": "images candidates create", "image_story_save": "stories save-revision-from-files", "image_profile_resolve": "images style resolve", "image_profile_init": "images style create",
               "image_profile_example_add": "images examples create", "image_profile_example_remove": "images examples delete",
               "image_profile_get": "guidelines show", "image_profile_diff": "guidelines versions diff", "image_profile_save": "guidelines save-revision",
               "image_profile_history": "guidelines versions list", "guidelines_get": "guidelines show", "guidelines_resolve": "guidelines resolve",
               "guidelines_diff": "guidelines versions diff", "guidelines_save": "guidelines save-revision", "guidelines_history": "guidelines versions list"}
    assert set(VERB_OF) == built
    assert all(tuple(words.split()) in BY_PATH for words in VERB_OF.values())
    for name in unbuilt:
        assert name not in VERB_OF



def test_operator_verbs_declare_their_flags_and_print_them_in_the_usage_line():
    from .command_grammar import usage_line
    from .command_registry import GRAMMAR

    for verb in (verb for verb in GRAMMAR if verb.cli_function.startswith("system_cli:")):
        assert verb.options is not None, verb.words
        line = usage_line(verb, True)
        assert line.startswith("papyrus " + verb.words) and all(f"--{name}" in line or any(item.name == name for item in verb.positionals) for name in verb.options), verb.words


# The site-writing analysis verbs (the operator and session slice): they run only with --auth iam.
ANALYSIS_WRITES = {f"system analysis {name}" for name in ("create-reindex-assignment", "run-profile", "run-assignment", "publish-graph-snapshot", "import-graph-artifact")}


def words_of_verbs_moved_by_parity_modules():
    from .command_registry import PARITY

    return frozenset(PARITY.declarations)


def routes_of_commands_added_by_parity_modules():
    from .command_registry import PARITY

    return frozenset(command.route for command in PARITY.new_commands)


def test_system_read_verbs_are_reads_and_operator_verbs_are_cli_only():
    from .command_registry import GRAMMAR, OPERATOR_WRITE, SYSTEM_READ

    reads = [verb for verb in GRAMMAR if verb.lane == SYSTEM_READ]
    assert {verb.words for verb in reads} == {"system deployments show", "system costs show", "system costs impact", "system corpora show", "system config show"}
    assert all(verb.access == "read" and verb.command.writes == "reads" for verb in reads)
    operators = [verb for verb in GRAMMAR if verb.cli_function.startswith("system_cli:")]
    moved_system_operator_verbs = [words for words in words_of_verbs_moved_by_parity_modules() if words.startswith("system ")]
    assert len(operators) + len(moved_system_operator_verbs) >= 28 and len(operators) <= 28
    assert all(verb.lane == OPERATOR_WRITE and not verb.route and verb.noun == "system" for verb in operators)
    assert {verb.words for verb in GRAMMAR if verb.noun == "system" and verb.lane == OPERATOR_WRITE} - {verb.words for verb in operators} == {"system search-document rebuild", "system authority digest", "system release verify", *ANALYSIS_WRITES} - frozenset(words_of_verbs_moved_by_parity_modules())


# --- the remaining editorial groups (PPY-e509d3) -----------------------------------------------------------------------------------------------------


# --- the stories group (PPY-617c64, PPY-802c06) ------------------------------------------------------------------------------------------------------

OLD_STORY_ROUTES = {"stories:search", "stories:show", "stories:versions-list", "stories:evidence-list", "stories:procedure-show", "stories:preview-show", "stories:save-revision", "stories:set-rating", "stories:request-publish"}


def test_new_story_commands_are_signed_in_writes_or_operation_rows():
    added_by_parity = routes_of_commands_added_by_parity_modules()
    for command in REGISTRY:
        if command.group == "stories" and command.route not in OLD_STORY_ROUTES and command.route not in added_by_parity and command.command != "list":   # list is the search slice's
            if command.operation:
                # Operation-table commands (suggest-rating, confirm-rating) take their caller rules from the operation table, which
                # lets an agent suggest and refuses an agent's confirmation; they are not limited to a signed-in person.
                assert command.handler == "run_operation", command.route
            else:
                assert command.signed_in_only, command.route


def test_a_story_command_cannot_be_called_by_its_old_tool_name():
    from features_backend.fixtures.tool_session import call_tool
    from .command_runner import ToolForbidden

    staff = StaffReads(client=object())
    with pytest.raises(ToolForbidden, match="papyrus and papyrus_write"):
        call_tool(STAFF_PRINCIPAL, "stories_create", {"title": "x"}, staff=staff)


def test_stories_group_has_no_operator_extras():
    added_by_parity = routes_of_commands_added_by_parity_modules()
    for command in REGISTRY:
        if command.group == "stories" and command.route not in added_by_parity:
            assert command.schema_for(True) == command.schema_for(False), command.route
            assert not (command.operator_extra or command.operator_optional or command.operator_rules or command.cli_flag_aliases), command.route


def test_operator_write_stories_verbs_are_cli_only():
    from .command_registry import GRAMMAR, OPERATOR_WRITE
    from .mcp_tools import _runnable

    staff = StaffReads(client=object())
    operator_only = [verb for verb in GRAMMAR if verb.noun == "stories" and verb.lane == OPERATOR_WRITE]
    expected_operator_only = ["stories backfill-checklists", "stories write-outline", "stories write-draft", "stories fire-triggers",
                              "stories repair-versions", "stories repair-image-paths", "stories quality teach", "stories quality prove", "stories backfill-reference-links", "stories link-references"]
    moved_by_parity = words_of_verbs_moved_by_parity_modules()
    assert [verb.words for verb in operator_only] == [words for words in expected_operator_only if words not in moved_by_parity]
    assert not any(_runnable(verb, staff) for verb in operator_only)
    wrapped = [verb for verb in GRAMMAR if verb.noun == "stories" and verb.lane != OPERATOR_WRITE and verb.cli_function]
    assert not any(_runnable(verb, staff) for verb in wrapped)   # command-line wrappers (raise-rating-review) never run on the hosted tools
    assert all(_runnable(verb, staff) for verb in GRAMMAR if verb.noun == "stories" and verb.lane != OPERATOR_WRITE and not verb.cli_function)


def test_clear_rating_is_an_editorial_write_that_quotes_the_version_and_revision():
    from .command_registry import BY_PATH, EDITORIAL

    verb = BY_PATH[("stories", "clear-rating")]
    assert verb.lane == EDITORIAL and verb.access == "write"
    assert set(verb.command.schema_for(False)["required"]) == {"lineageId", "expectedCurrentVersionId", "expectedRevision"}



def test_the_operator_commands_of_references_knowledge_and_guidelines_declare_their_flags():
    from .command_registry import CLI_ANY, GRAMMAR, OPERATOR_WRITE

    wrapped = [verb for verb in GRAMMAR if verb.cli_function and verb.noun in ("references", "knowledge", "guidelines")]
    moved_of_these_groups = [words for words in words_of_verbs_moved_by_parity_modules() if words.split()[0] in ("references", "knowledge", "guidelines")]
    assert len(wrapped) + len(moved_of_these_groups) >= 130
    for verb in wrapped:
        assert verb.lane in (OPERATOR_WRITE, CLI_ANY) and not verb.route
        assert verb.options is not None, verb.words
# --- end references, knowledge and editorial operator commands ---


# --- the named staff tools are gone (step d) ----------------------------------------------------------------------------------------------------------

def test_the_argv_the_card_sends_parse_in_the_grammar():
    from .command_grammar import Run, parse_command

    sent = [["stories", "show", "s1"], ["stories", "evidence", "list", "s1"], ["stories", "procedure", "show", "s1"], ["references", "show", "r1"],
            ["reviews", "list", "--subject-type=story", "--subject-id=s1", "--state=open"],
            ["reviews", "answer", "r1", "--revision=2026-12-08T00:00:00Z", "--decision=approve", "--feedback=-starts with a dash"],
            ["references", "approve", "r1", "--version-id=v1", "--revision=t", "--note=-starts with a dash"],
            ["references", "reject", "r1", "--version-id=v1", "--revision=t", "--note=No"],
            ["references", "set-rating", "r1", "--version-id=v1", "--revision=t", "--stars=4"],
            ["stories", "set-rating", "s1", "--version-id=v1", "--revision=[\"t\",null]", "--stars=4"],
            ["today"], ["stories", "list", "--status=draft", "--limit=20"], ["stories", "preview", "show", "s1"],
            ["images", "uploads", "create", "--story=s1", "--filename=a.png", "--media-type=image/png", "--bytes=10", "--sha256=ab", "--image-type=cover-illustration"],
            ["images", "candidates", "create", "--story=s1", "--image-type=cover-illustration", "--upload=u1", "--credit=-starts with a dash", "--licence=CC BY 4.0", "--source-url=https://example.org/a"]]
    for argv in sent:
        parsed = parse_command(argv)
        assert isinstance(parsed, Run), argv
    words = {parse_command(argv).verb.words for argv in sent}
    from .mcp_tools import VIEW_COMMAND_WORDS

    assert words == set(VIEW_COMMAND_WORDS)


def test_no_product_text_names_a_removed_tool():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    removed = re.compile(r"\b(?:references_(?:show|search|concept-search|concept-get|decide|set-stars)|stories_(?:search|show|versions|evidence|next|save-draft|set-stars|request-publish)"
                         r"|assignments_(?:list|show)|reviews_(?:list|show|answer))\b|PAPYRUS_MCP_UNIFIED_TOOLS|unifiedTools")
    found = []
    paths = [root / "docs" / name for name in ("mcp.md", "mcp-host-trial.md", "mcp-publish-requests.md", "search-document.md")]
    paths += [path for folder in ("lib/mcp", "src/papyrus_content/data/skills", "src/papyrus_content/data/guides") for path in (root / folder).rglob("*") if path.is_file()]
    for path in paths:
        text = re.sub(r"## Upgrading from named tools.*?(?=\n## |\Z)", "", path.read_text(encoding="utf-8"), flags=re.S)   # the one section that tells a host what changed
        found += [f"{path.relative_to(root).as_posix()}: {match}" for match in removed.findall(text)]
    assert not found, found


# --- registry routes use the grammar's words (PPY-a7d948) ---------------------------------------------------------------------------------------

ROUTE_SPELLED_DIFFERENTLY_BECAUSE_THE_VERB_HAS_NO_SUB_WORD = {"today:show"}

HANDLERS_NAMED_AFTER_THEIR_ROUTE = {
    "references:approve": "reference_approve", "references:reject": "reference_reject", "references:set-rating": "reference_set_rating",
    "references:clear-rating": "reference_clear_rating", "stories:versions-list": "story_versions_list", "stories:save-revision": "story_save_revision",
    "stories:set-rating": "story_set_rating", "stories:evidence-list": "story_evidence_list", "stories:procedure-show": "story_procedure_show",
    "knowledge:concepts-search": "knowledge_concept_search", "knowledge:concepts-show": "knowledge_concept_show",
}


def test_every_verbs_route_is_its_noun_and_its_sub_noun_and_verb_joined_by_a_hyphen():
    from papyrus_content.command_registry import GRAMMAR

    wrong = {}
    for verb in GRAMMAR:
        if verb.route and verb.route not in ROUTE_SPELLED_DIFFERENTLY_BECAUSE_THE_VERB_HAS_NO_SUB_WORD:
            expected = f"{verb.noun}:{'-'.join(word for word in (verb.sub_noun, verb.verb) if word)}"
            if verb.route != expected:
                wrong[verb.words] = (verb.route, expected)
    assert not wrong


def test_no_route_is_shared_by_two_verbs():
    from papyrus_content.command_registry import GRAMMAR

    routes = [verb.route for verb in GRAMMAR if verb.route]
    assert sorted(route for route in set(routes) if routes.count(route) > 1) == []


def test_the_handlers_of_the_renamed_routes_are_the_route_with_underscores():
    assert {route: BY_ROUTE[route].handler for route in HANDLERS_NAMED_AFTER_THEIR_ROUTE} == HANDLERS_NAMED_AFTER_THEIR_ROUTE


# --- one home for command descriptions (PPY-179669) -----------------------------------------------------------------------------------------------

def test_only_reader_commands_carry_a_description_because_a_staff_commands_text_is_its_verbs():
    assert [command.route for command in REGISTRY if command.audience == "staff" and command.description] == []
    assert [command.route for command in REGISTRY if command.audience == "reader" and not command.description] == []


def test_the_old_command_line_serves_no_group_the_grammar_owns():
    from papyrus.operator.help_dispatch import route_tree

    tree = route_tree()
    for group in ("ops", "images", "figures", "guidelines", "editorial", "references", "knowledge", "ideas", "editions", "videos", "readers"):
        assert group not in tree


def test_the_grammar_keeps_no_table_of_removed_names():
    import importlib
    import pkgutil

    from . import command_registry, grammar

    assert not [name for name in dir(command_registry) if "FORMER" in name.upper()]
    holders = [info.name for info in pkgutil.iter_modules(grammar.__path__)
               if [name for name in vars(importlib.import_module(f"{grammar.__name__}.{info.name}")) if "FORMER" in name.upper()]]
    assert holders == []


# --- one verb naming rule across groups (PPY-142601) ------------------------------------------------------------------------------------------------

CLOSED_VERBS = frozenset({"list", "show", "search", "create", "update", "delete", "save-revision", "approve", "reject", "publish", "unpublish", "request-publish",
                          "schedule", "answer", "link", "unlink", "run", "check"})
FIELD_VERB = re.compile(r"^(set|clear)-[a-z]+(-[a-z]+)*$")

#: A verb outside the closed set is a real domain action no list, show or create says. Add one only with its reason here.
DOMAIN_VERBS = {
    "impact": "reads what the budget check would mean for the site: which agents count as paid and whether a normal week fits (the report of agent_policy.free_work, for a site whose sign-in is not an operator's)",
    "list-concepts": "reads the core concepts a section lists for every agent working in it: a list of the section's links, not a list of sections or of Concepts (the command's name since before it joined the grammar)",
    "link-concept": "adds a Concept to a section's core concepts, or changes its note: link is the verb for two records, and a section's core concepts are a field of the section row, not a record of their own",
    "unlink-concept": "removes a Concept from a section's core concepts: the inverse of link-concept",
    "describe": "sets a Concept's description: the words its page uses, with who wrote them recorded; neither create nor update of the Concept's identity",
    "accept-description": "accepts the description a Concept already has so its page uses it; a decision, neither create nor update",
    "publish-page": "writes and publishes a Concept's wiki page from its current words: a publish of a derived page, not an update of the Concept",
    "recheck": "runs the facts check on the newest words of an X Delivery and records its result for that version: a check of words, neither a read nor an update of the Delivery's words",
    "stop": "turns an example off so the next draft does not read it: the example and its history stay, so it is not a delete, and it is not an update of the example's words",
    "propose": "adds a learned rule in the proposed state, with the Deliveries that show it: it has no effect until an admin accepts it, so it is neither a create of a live rule nor an update",
    "learn": "runs the learner over the edits people made and the posts they approved: a read of two kinds of records that writes only proposed rules, neither create nor update",
    "accept": "an admin's decision that makes a proposed learned rule live for the drafter: a state change with a recorded reason, neither create nor update of the rule's words",
    "retire": "takes an accepted learned rule out of the drafter's reading at any time: the rule and its history stay, so it is not a delete; for a Story, take it out of service with a reason and a redirect",
    "prime-rubric": "shows, or with --send sends, the rubric that primes a site's classifier: a preview that writes only the saved rubric text, not a create or update of any record the person names",
    "enable": "turns a monitor on: a switch on a record's state, neither create nor update of its settings (the same word as disable)",
    "disable": "turns a monitor off: a switch on a record's state, neither create nor update of its settings",
    "status": "a monitor's settings, routing and when each part runs next: a read that joins records, neither a list nor a show of one",
    "worklist": "the fact-check step's answer sheet: the sources and passages a version cites, to be answered; a read that is not a list or a show of a record",
    "record": "check the answers of the fact-check step against the text and the sources and record the result only when every one holds: neither create nor update",
    "convert": "rewrite a Story's <Citation> components as [@key] markers and front matter citations, a dry run unless --apply saves the next version: a transformation, neither create nor update",
    "members": "lists the sampled References that belong to one topic: a membership read, not a list of topics or of one kind of record",
    "context": "places the pending References into a finished topic analysis's clusters and stores the result: a derived record, not a list, show or create (PPY-2a8d9a)",
    "model": "Fits (or, with --dry-run, previews) a topic analysis: neither a list nor a show nor a create, and it is the plan of record's own verb (PPY-2bb2a9).",
    "coverage": "what the newsroom has already published or is drafting about a lead, found by keywords, shared References and topic clusters: a read that is neither a search of one field nor a list of one kind of record (PPY-1ef7bb)",
    "dismiss": "sets one finding of a saved version's check aside with a recorded reason and who decided: neither a delete of the finding (the check keeps it) nor an update of the version's text",
    "adopt": "make a candidate Concept an accepted one: neither create nor approve",
    "assemble": "make or refill one list's coming issue now, the assembler's own run: a draft Announcement and email Delivery filled from the Stories that qualify; neither a create nor an update of one record (PPY-dc5d9e)",
    "attach-pdf": "store an uploaded PDF as an attachment of a Reference and replace its captured text with the PDF's text: neither a create of the attachment alone nor an update of the text",
    "request": "ask a person for a file the agent could not fetch: it reads and writes nothing",
    "apply": "put a chosen picture on a Story: it changes the Story, not the picture",
    "check-lenses": "run the four review lenses' checks on a Story's current version: neither a check of one thing nor a list of findings of one kind",
    "import-translation": "attach finished copy written elsewhere as a Story's translation: neither a create nor an update of the Story",
    "merge": "retire a duplicate Concept into the one that stays, its names and links moving: neither a create nor an update of one record",
    "change-kind": "give a Concept another kind, its key and links following: neither an update of its fields nor a create",
    "assign-research": "open a research assignment on a Story and move an idea to reporting: the Story's research direction, neither a create of an Assignment alone nor an update of the Story",
    "apply-research-packet": "put a finished research packet on its Assignment's Story as the research step's record: neither a create nor an update of one record",
    "complete": "close a checklist step with a state and a reason: an update that also moves the procedure; for LinkedIn, finish signing in with the code LinkedIn gave, the second step of signing in",
    "confirm": "a person turns an agent's suggestion into the decision",
    "correct": "publish a dated correction of an earlier public version",
    "diff": "show what saving would change without saving",
    "discard": "reject a candidate picture or a round: a different action from delete",
    "explain": "say why a Delivery is blocked or was chosen: reads the reasoning, not a record",
    "export": "write records out to files on this machine",
    "generate": "spend the image provider's budget to make pictures",
    "pause": "stop a run, a procedure or announcing, keeping its state",
    "preview": "build what would be made and send or save nothing",
    "redirect": "send a waiting run a new direction",
    "refresh": "rebuild a published page from its source",
    "release": "let a held Delivery go now",
    "render": "draw a figure from its source",
    "resolve": "compute the effective value of a guideline or a style from its layers",
    "resume": "restart what pause stopped",
    "retry": "try a failed Delivery again",
    "save-revision-from-files": "save-revision with the body and its pictures read from files on this machine, so the command line alone offers it",
    "select": "record the pick among candidates",
    "spike": "set an idea aside with a reason",
    "suggest": "propose, never decide: links, a rating, a time, a rewrite",
    "suppress": "hide a Story's history on purpose",
    "undo": "take a run's writes back",
    "unapply": "take an applied picture off a Story and put back what it replaced: the opposite of apply",
    "unlock": "let the system choose a pinned block again",
    "test-send": "mail one test copy of a newsletter issue to the address of the signed-in account (PPY-e490d0): it changes no record and reaches no reader, so it is neither a create nor an update nor a release",
    "wake": "start a waiting run now",
    "withdraw": "pull back a posted Announcement",
    "author": "chooses who posts on LinkedIn, a company page or a member: a choice that forgets the earlier connection, neither create nor update of a record",
    "mode": "chooses whether LinkedIn announces: a switch on the connection, neither create nor update of a record",
    "connect": "starts signing in to LinkedIn and prints the address to open: it changes no record a person edits",
    "disconnect": "forgets the LinkedIn tokens and pauses LinkedIn announcements: the opposite of connect",
}

VERBS_OUTSIDE_THE_RULE = {"today"}   # a top-level verb with no sub-word


def _editorial_or_system_read_verbs():
    from .command_registry import EDITORIAL, GRAMMAR, SYSTEM_READ

    return [verb for verb in GRAMMAR if verb.lane in (EDITORIAL, SYSTEM_READ) and verb.words not in VERBS_OUTSIDE_THE_RULE]


def test_every_editorial_and_system_read_verb_is_in_the_closed_set_or_a_named_domain_verb():
    moved_by_parity = words_of_verbs_moved_by_parity_modules()
    outside = sorted(verb.words for verb in _editorial_or_system_read_verbs()
                     if verb.verb not in CLOSED_VERBS and not FIELD_VERB.match(verb.verb) and verb.verb not in DOMAIN_VERBS and verb.words not in moved_by_parity)
    assert outside == []


def test_no_editorial_or_system_read_verb_has_a_hyphenated_sub_noun():
    assert sorted(verb.words for verb in _editorial_or_system_read_verbs() if "-" in verb.sub_noun) == []


def test_every_domain_verb_is_used_and_has_a_reason():
    used = {verb.verb for verb in _editorial_or_system_read_verbs()}
    assert set(DOMAIN_VERBS) <= used and all(len(reason.split()) >= 3 for reason in DOMAIN_VERBS.values())
    assert not set(DOMAIN_VERBS) & CLOSED_VERBS


def test_the_same_action_has_the_same_verb_in_every_group():
    saves = sorted(verb.words for verb in _editorial_or_system_read_verbs() if verb.verb.startswith("save-") or verb.verb in {"save", "draft"})
    assert all(words.split()[-1] == "save-revision" or words == "stories save-revision-from-files" for words in saves), saves


def test_the_papyrus_tool_description_and_the_server_instructions_name_skills_list_next_to_guide_list():
    from pathlib import Path

    from .mcp_tools import PAPYRUS_DESCRIPTION

    assert "`guide --list` lists workflow recipes and `skills list` the skills you can load" in PAPYRUS_DESCRIPTION
    transport = (Path(__file__).resolve().parents[2] / "lib" / "mcp" / "transport.ts").read_text(encoding="utf-8")
    assert "`guide --list` lists the workflow guides and `skills list` the skills you can load" in transport
