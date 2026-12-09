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
    from .mcp_tools import CARD_COMMANDS

    words = {verb.words for verb in GRAMMAR}
    sets = {f"hosted_commands.{name}": value for name, value in vars(hosted).items() if name.isupper() and isinstance(value, frozenset)}
    sets.update({"StaffReads._STEP_COMMANDS": set(StaffReads._STEP_COMMANDS.values()), "CARD_COMMANDS": set(CARD_COMMANDS), "STAFF_COMMAND_WORDS": STAFF_COMMAND_WORDS})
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
        available_commands = frozenset({"stories list-evidence"})

        def __init__(self, client):
            pass

        def story_list_evidence(self, principal, **arguments):
            calls.append(arguments)
            return {"evidence": []}

    import papyrus_content.graphql_authoring as graphql_authoring
    import papyrus_content.command_runner as command_runner

    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda *a, **k: (object(), {}))
    monkeypatch.setattr(command_runner, "StaffReads", RecordingStaff)
    run_registered_command("stories:list-evidence", ["--lineage-id", "story-1", "--limit", "5"])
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
    assert staff.story_next_steps(operator, lineageId="story-1") == staff.story_next_steps(STAFF_PRINCIPAL, lineageId="story-1")
    view = staff.story_next_steps(STAFF_PRINCIPAL, lineageId="story-1")
    assert view["procedure"] and view["suggest"]
    assert all(step["command"] is None or step["command"].startswith("stories ") for step in view["procedure"]["steps"])


def test_the_command_line_runs_every_registered_command_as_the_operator(monkeypatch):
    seen = []

    class RecordingStaff:
        available_commands = frozenset({"stories list-versions"})

        def __init__(self, client):
            pass

        def story_list_versions(self, principal, **arguments):
            seen.append(principal.is_operator)
            return {"versions": []}

    import papyrus_content.graphql_authoring as graphql_authoring
    import papyrus_content.command_runner as command_runner

    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda *a, **k: (object(), {}))
    monkeypatch.setattr(command_runner, "StaffReads", RecordingStaff)
    run_registered_command("stories:list-versions", ["--lineage-id", "story-1"])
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


def test_reviews_are_subject_scoped_for_an_external_principal_and_wide_for_the_operator(monkeypatch):
    from .command_runner import run_command

    staff = StaffReads(client=object())
    with pytest.raises(ValueError, match="Invalid argument|Missing required|Unknown argument"):
        run_command(STAFF_PRINCIPAL, "reviews list", {}, staff=staff)
    with pytest.raises(ValueError, match="Invalid argument|Missing required|Unknown argument"):
        run_command(STAFF_PRINCIPAL, "reviews list", {"subjectType": "story", "subjectId": "s", "raisedBy": "someone"}, staff=staff)
    with pytest.raises(ValueError, match="Invalid argument|Missing required|Unknown argument"):
        run_command(STAFF_PRINCIPAL, "reviews answer", {"id": "r", "decision": "approve"}, staff=staff)

    import papyrus_content.review_requests as review_requests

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


UNWIRED_TOOL_TABLES_THAT_ONLY_TESTS_AND_DOCS_USE = {
    "story_signals_mcp.py": "stars and signals tools; not served by the hosted MCP",
    "page_refresh/mcp.py": "page refresh tools; not served by the hosted MCP",
    "images/mcp.py": "image tools; not served by the hosted MCP",
    "images/generate.py": "writes the image tool schema file that images/mcp.py reads",
}


def test_no_mcp_tool_is_defined_outside_the_registry_except_the_shrink_only_list_of_unwired_tables():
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
    assert defining_tools <= set(UNWIRED_TOOL_TABLES_THAT_ONLY_TESTS_AND_DOCS_USE), sorted(defining_tools - set(UNWIRED_TOOL_TABLES_THAT_ONLY_TESTS_AND_DOCS_USE))


# --- the papyrus grammar (PPY-b46a52) ---------------------------------------------------------------------------------------------------------------

NEW_NAMES = {
    "references:search": ["references search"], "references:show": ["references show"],
    "knowledge:concepts-search": ["knowledge concepts search"], "knowledge:concepts-show": ["knowledge concepts show"],
    "stories:search": ["stories search"], "stories:show": ["stories show"], "stories:list-versions": ["stories list-versions"],
    "stories:list-evidence": ["stories list-evidence"], "stories:next-steps": ["stories next-steps"],
    "assignments:list": ["assignments list"], "assignments:show": ["assignments show"],
    "stories:save-revision": ["stories save-revision"], "references:approve": ["references approve"], "references:reject": ["references reject"],
    "references:set-rating": ["references set-rating"], "stories:set-rating": ["stories set-rating"],
    "reviews:list": ["reviews list"], "reviews:show": ["reviews show"], "reviews:answer": ["reviews answer"],
    "stories:request-publish": ["stories request-publish"],
    "today:show": ["today"], "sites:list": ["sites list"],
    # --- references and knowledge (PPY-617c64, PPY-08bb30) ---
    "references:read-text": ["references read-text"], "references:add": ["references add"], "references:clear-rating": ["references clear-rating"],
    "references:set-section": ["references set-section"], "references:link-concept": ["references link-concept"], "references:unlink-concept": ["references unlink-concept"],
    "knowledge:proposals-list": ["knowledge proposals list"], "knowledge:proposals-show": ["knowledge proposals show"],
    "knowledge:proposals-approve": ["knowledge proposals approve"], "knowledge:proposals-reject": ["knowledge proposals reject"],
    "knowledge:concepts-related": ["knowledge concepts related"], "knowledge:concepts-adopt": ["knowledge concepts adopt"], "knowledge:concepts-merge": ["knowledge concepts merge"],
    "knowledge:sections-list": ["knowledge sections list"], "knowledge:sections-show": ["knowledge sections show"], "knowledge:sections-create": ["knowledge sections create"],
    "knowledge:relations-list": ["knowledge relations list"],
    # --- end references and knowledge ---
    # --- images, figures, guidelines and system (PPY-9ee137, PPY-7f1d9e) ---
    "images:show-capabilities": ["images show-capabilities"], "images:preview-prompt": ["images preview-prompt"], "images:generate": ["images generate"],
    "images:list-candidates": ["images list-candidates"], "images:show-candidate": ["images show-candidate"], "images:select": ["images select"],
    "images:apply": ["images apply"], "images:discard": ["images discard"], "images:resolve-style": ["images resolve-style"], "images:draft-style": ["images draft-style"],
    "images:add-style-example": ["images add-style-example"], "images:remove-style-example": ["images remove-style-example"], "images:upload-picture": ["images upload-picture"],
    "figures:check": ["figures check"], "figures:show-rules": ["figures show-rules"], "figures:show-primitives": ["figures show-primitives"], "figures:show-design-system": ["figures show-design-system"], "figures:render": ["figures render"],
    "figures:show-directive": ["figures show-directive"], "figures:localize": ["figures localize"], "figures:save-variant": ["figures save-variant"],
    "guidelines:show": ["guidelines show"], "guidelines:resolve": ["guidelines resolve"], "guidelines:list-versions": ["guidelines list-versions"], "guidelines:diff": ["guidelines diff"],
    "guidelines:save-version": ["guidelines save-version"], "guidelines:check-draft": ["guidelines check-draft"], "guidelines:run-editorial-checks": ["guidelines run-editorial-checks"],
    "guidelines:suggest-rewrite": ["guidelines suggest-rewrite"], "guidelines:check-version": ["guidelines check-version"], "guidelines:list-languages": ["guidelines list-languages"],
    "guidelines:set-languages": ["guidelines set-languages"], "guidelines:check-files": ["guidelines check-files"], "guidelines:diff-files": ["guidelines diff-files"],
    "guidelines:save-files": ["guidelines save-files"], "guidelines:export-files": ["guidelines export-files"],
    "system:deployments-status": ["system deployments status"], "system:costs-summary": ["system costs summary"], "system:corpora-status": ["system corpora status"],
    "system:config-show": ["system config show"],
    "stories:list": ["stories list"], "references:list": ["references list"],   # ranked discovery (PPY-388a28)
    "stories:suggest-rating": ["stories suggest-rating"], "stories:confirm-rating": ["stories confirm-rating"],   # the old ratings group (PPY-e509d3)
    "stories:create": ["stories create"], "stories:update": ["stories update"], "stories:save-revision-from-files": ["stories save-revision-from-files"],
    "stories:move-stage": ["stories move-stage"], "stories:complete-step": ["stories complete-step"], "stories:localize": ["stories localize"],
    "stories:list-localizations": ["stories list-localizations"], "stories:link-reference": ["stories link-reference"],
    "stories:unlink-reference": ["stories unlink-reference"], "stories:link-concept": ["stories link-concept"], "stories:unlink-concept": ["stories unlink-concept"],
    "stories:link-story": ["stories link-story"], "stories:unlink-story": ["stories unlink-story"], "stories:schedule-publish": ["stories schedule-publish"],
    "stories:suppress-history": ["stories suppress-history"],
    "stories:cancel-schedule": ["stories cancel-schedule"], "stories:publish": ["stories publish"], "stories:unpublish": ["stories unpublish"],
    "stories:refresh-page": ["stories refresh-page"], "stories:spike": ["stories spike"], "stories:retire": ["stories retire"], "stories:delete": ["stories delete"],
    "stories:clear-rating": ["stories clear-rating"],
    "stories:add-note": ["stories add-note"], "stories:suggest-links": ["stories suggest-links"], "stories:list-scheduled": ["stories list-scheduled"],   # the stories operator commands
    "stories:suggest-publish-time": ["stories suggest-publish-time"],
    # --- references, knowledge and editorial operator commands (legacy-routes slice) ---
    "references:link-reference": ["references link-reference"], "guidelines:show-editorial-context": ["guidelines show-editorial-context"],
    # --- end references, knowledge and editorial operator commands ---
}
# PPY-50ce3b: the automation and distribution commands are each named by their route's own words
from .registry_automation import AUTOMATION_COMMANDS  # noqa: E402

NEW_NAMES.update({command.route: [f"{command.group} {command.command}"] for command in AUTOMATION_COMMANDS if command.route not in NEW_NAMES})


def test_every_staff_command_has_a_grammar_verb_and_reader_commands_have_none():
    from .command_registry import GRAMMAR, VERBS_BY_ROUTE

    assert {command.route for command in REGISTRY if command.audience == "staff"} == set(VERBS_BY_ROUTE)
    assert not {"reader:comment", "reader:submit"} & set(VERBS_BY_ROUTE)
    assert len(GRAMMAR) == len({verb.path for verb in GRAMMAR})


def test_the_new_name_table():
    from .command_registry import VERBS_BY_ROUTE

    assert {route: [verb.words for verb in verbs] for route, verbs in VERBS_BY_ROUTE.items()} == NEW_NAMES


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
    assert {verb.words for verb in GRAMMAR if verb.lane == OPERATOR_WRITE and not verb.cli_function} == {"knowledge concepts merge", "stories save-revision-from-files"}
    writes = {verb.words for verb in GRAMMAR if verb.access == "write" and not verb.cli_function}
    assert writes >= {
        "stories save-revision", "references approve", "references reject", "references set-rating", "stories set-rating", "reviews answer", "stories request-publish",
        "references add", "references clear-rating", "references set-section", "references link-concept", "references unlink-concept", "references link-reference",
        "knowledge proposals approve", "knowledge proposals reject", "knowledge concepts adopt", "knowledge concepts merge", "knowledge sections create",
        "images generate", "images select", "images apply", "images discard", "images add-style-example", "images remove-style-example", "images upload-picture",
        "figures localize", "figures save-variant", "guidelines save-version", "guidelines check-version", "guidelines set-languages", "guidelines save-files",
        "stories save-revision-from-files", "stories clear-rating", "stories create", "stories update", "stories move-stage", "stories complete-step", "stories localize",
        "stories link-reference", "stories unlink-reference", "stories link-concept", "stories unlink-concept", "stories link-story", "stories unlink-story",
        "stories schedule-publish", "stories cancel-schedule", "stories publish", "stories unpublish", "stories refresh-page", "stories spike", "stories retire", "stories delete",
    }
    assert {"assignments create", "procedures run", "procedures wake", "procedures pause", "announcements release", "announcements set-budget", "announcements update-settings"} <= writes
    assert not {"procedures list", "procedures show-run", "monitors list", "announcements list-scheduled", "announcements show-budget", "reviews list"} & writes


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
            assert not re.search(r"\b(?!based_on\b|not_applicable\b)[a-z]+_[a-z-]+\b", text), (verb.words, text)   # based_on and not_applicable are values a flag takes
            assert not re.search(r"\b[a-z]+[A-Z]\w*\b", text), (verb.words, text)


def test_every_example_guide_and_skill_command_parses():
    from importlib import resources

    from .command_grammar import CommandLineError, Run, parse_command, tokenize
    from .command_registry import GRAMMAR

    def parses(line, body=None, cli=False):
        try:
            return parse_command(tokenize(line), body=body, cli=cli)
        except CommandLineError:
            return parse_command(tokenize(line), body="Text", cli=cli)   # a command that takes the text in the body (guidelines check-draft)

    for verb in (verb for verb in GRAMMAR if not verb.cli_function):   # a CLI-only operator verb passes its flags through unparsed
        for example in verb.examples:
            parsed = parses(example, "Text" if verb.body else None, cli=bool(verb.cli_function))
            assert isinstance(parsed, Run) and parsed.verb is verb, example
    data = resources.files("papyrus_content").joinpath("data")
    texts = [entry.read_text(encoding="utf-8") for entry in data.joinpath("guides").iterdir()] + [data.joinpath("skills", "papyrus", "SKILL.md").read_text(encoding="utf-8")]
    fenced = [line for text in texts for block in re.findall(r"```\n(.*?)```", text, re.S) for line in block.splitlines() if line.startswith("papyrus ")]
    assert len(fenced) >= 15
    for line in fenced:
        parsed = parses(line, "Text" if "save-revision" in line else None)
        assert isinstance(parsed, Run) or parsed is not None, line


# --- automation and distribution (PPY-50ce3b) ---------------------------------------------------------------------------------------------------

def _automation_formers():
    from .grammar import announcements, assignments, monitors, procedures, reviews

    return [former for module in (assignments, procedures, monitors, announcements, reviews) for former in module.FORMER]


# --- references, knowledge and editorial operator commands (legacy-routes slice) -----------------------------------------------------------------------------
def _legacy_slice_formers():
    """The Formers of the references and knowledge groups and the guidelines entries for the old ``editorial`` words."""
    from .grammar import guidelines, knowledge, references

    return [*references.FORMER, *knowledge.FORMER, *(former for former in guidelines.FORMER if former.old.split()[0] == "editorial")]
# --- end references, knowledge and editorial operator commands ---


def test_every_former_route_of_the_migrated_groups_points_to_a_verb_that_parses():
    from .command_grammar import CommandLineError, parse_command
    from .command_registry import BY_PATH

    formers = [*_automation_formers(), *_legacy_slice_formers()]
    assert len(formers) >= 70
    for former in formers:
        with pytest.raises(CommandLineError) as hint:
            parse_command(former.old.split(), runnable=lambda verb: True)
        assert hint.value.code == "unknown_command" and all(f"'{name}'" in hint.value.message for name in former.new), former.old
        for name in former.new:
            verb = BY_PATH[tuple(name.split())]
            assert verb.path == tuple(name.split()), name


def test_operator_verbs_name_an_importable_function():
    import importlib

    from .command_registry import GRAMMAR

    wrapped = [verb for verb in GRAMMAR if verb.cli_function]
    assert len(wrapped) >= 60
    for verb in wrapped:
        module, _, name = verb.cli_function.partition(":")
        target = module if module.startswith(("papyrus_content.", "papyrus.")) else f"papyrus_content.{module}"
        assert callable(getattr(importlib.import_module(target), name)), verb.words


# Files that name a removed command on purpose, and why: the operation table's own sources keep nothing removed (they are regenerated), so they are not listed.
REMOVED_ROUTE_EXCLUDED = {
    "docs/releasing.md",                                  # the release-note table says what each removed command became
    "docs/distinctive-bump-plan.md", "docs/release-5-130-plan.md",   # dated release plans, written for the CLI of that release
    "src/papyrus/pod/context.py",                         # the generated context a pod carries says "by papyrus pod init"; a pod's copy must match it byte for byte
    "procedures/newsroom/tests/test_proposals_cli.py",    # a test that maps each removed proposals command to its readers verb
}
REMOVED_ROUTE_EXCLUDED_FOLDERS = ("docs/plans/", "features_backend/cli/", "features_backend/fixtures/", "project/")   # plans, the scenarios that type a removed command to see the hint, stored fixtures
REMOVED_ROUTE_FOLDERS = ("src", "lib", "components", "amplify", "docs", "skills", "infra", "scripts", ".agents", "procedures", "features", "features_backend", ".github", "app", "config")
REMOVED_ROUTE_FILES = ("AGENTS.md", "README.md", "package.json", "CONTRIBUTING_AGENT.md")


def test_no_product_text_names_a_removed_route():
    from pathlib import Path

    from .command_registry import BY_PATH, FORMER_BY_WORDS

    root = Path(__file__).resolve().parents[2]
    # Every command word a migrated group removed, from the registry (a word the grammar serves again is not removed). The operation table is regenerated from the grammar words, so it is checked too.
    routes = sorted({" ".join(words) for words in FORMER_BY_WORDS if words not in BY_PATH}, key=len, reverse=True)
    pattern = re.compile(r"papyrus(?: --(?:auth|site|backend)(?:=\S+| \S+))* (" + "|".join(re.escape(route) for route in routes) + r")(?![\w-])")
    suffixes = (".py", ".ts", ".tsx", ".md", ".tac", ".json", ".feature", ".mjs", ".cjs", ".sh", ".yml", ".yaml", ".txt")
    paths = [path for folder in REMOVED_ROUTE_FOLDERS if (root / folder).is_dir() for path in (root / folder).rglob("*")] + [root / name for name in REMOVED_ROUTE_FILES]
    found = []
    for path in paths:
        relative = path.relative_to(root).as_posix()
        if (not path.is_file() or path.suffix not in suffixes or relative in REMOVED_ROUTE_EXCLUDED or relative.startswith(REMOVED_ROUTE_EXCLUDED_FOLDERS)
                or "__pycache__" in relative or "node_modules" in relative or "CHANGELOG" in relative or "/vendor/" in relative or "mermaid" in relative
                or relative.endswith(("_test.py", ".test.ts", ".test.tsx"))):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if pattern.search(line):
                found.append(f"{relative}:{number}: {line.strip()[:120]}")
    assert not found, "\n".join(found[:20])


# --- images, figures, guidelines and system (PPY-9ee137, PPY-7f1d9e) -------------------------------------------------------------------------------

def test_the_images_figures_guidelines_and_system_groups_are_in_the_grammar():
    from .command_registry import GRAMMAR

    assert {verb.noun for verb in GRAMMAR} >= {"images", "figures", "guidelines", "system"}


def test_every_built_image_and_guideline_operation_has_one_verb_and_unbuilt_ones_none():
    from .command_registry import BY_PATH
    from .images.generation_binding import OPERATION_METHODS
    from .images.operations import OPERATIONS
    from .images.profile_handlers import PROFILE_HANDLERS

    built = {item.name for item in OPERATIONS if item.group in ("images", "guidelines")
             and (item.name in PROFILE_HANDLERS or item.name in OPERATION_METHODS or item.group == "guidelines")}
    unbuilt = {item.name for item in OPERATIONS if item.group == "images"} - built
    assert unbuilt == {"image_brief_draft", "image_search", "image_figure_add", "image_list", "image_retry", "image_iterate", "image_unapply", "image_review", "image_review_queue"}
    # The verb each built operation runs: image_profile_get/diff/save/history are guidelines show/diff/save-version/list-versions with --kind image.
    VERB_OF = {"image_capabilities": "images show-capabilities", "image_prompt_preview": "images preview-prompt", "image_generate": "images generate",
               "image_round_get": "images list-candidates", "image_candidate_get": "images show-candidate", "image_select": "images select", "image_apply": "images apply",
               "image_discard": "images discard", "image_profile_resolve": "images resolve-style", "image_profile_init": "images draft-style",
               "image_profile_example_add": "images add-style-example", "image_profile_example_remove": "images remove-style-example",
               "image_profile_get": "guidelines show", "image_profile_diff": "guidelines diff", "image_profile_save": "guidelines save-version",
               "image_profile_history": "guidelines list-versions", "guidelines_get": "guidelines show", "guidelines_resolve": "guidelines resolve",
               "guidelines_diff": "guidelines diff", "guidelines_save": "guidelines save-version", "guidelines_history": "guidelines list-versions"}
    assert set(VERB_OF) == built
    assert all(tuple(words.split()) in BY_PATH for words in VERB_OF.values())
    for name in unbuilt:
        assert name not in VERB_OF


def test_every_former_route_is_gone_from_the_cli_and_points_to_existing_words():
    from papyrus.operator.help_dispatch import route_tree
    from .command_registry import BY_PATH, FORMER_BY_WORDS

    tree = route_tree()
    mine = {words: former for words, former in FORMER_BY_WORDS.items() if words[0] in ("images", "figures", "guidelines", "ops") or words[:2] in {("editorial", "check"), ("editorial", "suggest"),
                                                                                                                                            ("editorial", "check-version"), ("editorial", "languages")}}
    assert len(mine) >= 60
    for words, former in mine.items():
        assert not any(path[:len(words)] == words for path in BY_PATH), former.old
        for name in former.new:
            target = tuple(name.split())
            # A word in a group that is not in the grammar yet (stories, knowledge, messages) is checked when that group moves.
            assert target in BY_PATH or target[0] not in {"images", "figures", "guidelines", "system", "knowledge", "references"}, (former.old, name)
    for group in ("ops", "images", "figures", "guidelines"):
        assert group not in tree
    assert "editorial" not in tree and "references" not in tree and "knowledge" not in tree   # the references, knowledge and editorial groups are served only by the grammar


def test_operator_verbs_keep_every_flag_of_their_old_usage_line():
    from papyrus.operator.command_usage import usage_for_path
    from .command_registry import GRAMMAR

    # An operator verb hands its words unparsed to the command it replaced, so no flag can be lost; its --help prints the old usage entry under the new words.
    for verb in (verb for verb in GRAMMAR if verb.cli_function.startswith("system_cli:")):
        entry = usage_for_path(list(verb.path))
        assert entry is not None and "papyrus " + verb.words in entry.render(), verb.words


# The site-writing analysis verbs (the operator and session slice): they run only with --auth iam.
ANALYSIS_WRITES = {f"system analysis {name}" for name in ("create-reindex-assignment", "run-profile", "run-assignment", "publish-graph-snapshot", "import-graph-artifact")}


def test_system_read_verbs_are_reads_and_operator_verbs_are_cli_only():
    from .command_registry import GRAMMAR, OPERATOR_WRITE, SYSTEM_READ

    reads = [verb for verb in GRAMMAR if verb.lane == SYSTEM_READ]
    assert {verb.words for verb in reads} == {"system deployments status", "system costs summary", "system corpora status", "system config show"}
    assert all(verb.access == "read" and verb.command.writes == "reads" for verb in reads)
    operators = [verb for verb in GRAMMAR if verb.cli_function.startswith("system_cli:")]
    assert len(operators) == 27 and all(verb.lane == OPERATOR_WRITE and not verb.route and verb.noun == "system" for verb in operators)
    assert {verb.words for verb in GRAMMAR if verb.noun == "system" and verb.lane == OPERATOR_WRITE} - {verb.words for verb in operators} == {"system search-document rebuild", "system config start-spime-history", "system config set-spime-mode", *ANALYSIS_WRITES}



# --- the remaining editorial groups (PPY-e509d3) -----------------------------------------------------------------------------------------------------

def test_every_remaining_editorial_former_points_to_a_verb():
    from papyrus.operator.help_dispatch import route_tree
    from .command_registry import BY_PATH, FORMER_BY_WORDS, GROUPS_BY_NAME

    first_words = {"ratings", "items", "ideas", "proposals", "reader", "sections", "messages", "home-page", "batch", "publication", "videos"}
    old_groups = {"ratings", "items", "proposals", "reader", "sections", "messages", "home-page", "batch", "publication"}
    mine = {words: former for words, former in FORMER_BY_WORDS.items() if words[0] in first_words and words not in {("videos", "render")}}
    assert len(mine) >= 50
    tree = route_tree()
    for words, former in mine.items():
        assert not any(path[:len(words)] == words for path in BY_PATH), former.old
        assert all(tuple(name.split()) in BY_PATH for name in former.new), former.old
        assert former.new or former.note, former.old
    assert not old_groups & set(tree) and not old_groups & {verb.noun for verb in BY_PATH.values()}
    for group in ("ideas", "editions", "videos", "readers"):
        assert group not in tree and group in GROUPS_BY_NAME
    from . import cli as content_cli

    assert not {route for route in content_cli.PORTED_COMMANDS if route.split(":")[0] in old_groups | {"ideas", "editions", "videos", "newsroom"}}

# --- the stories group (PPY-617c64, PPY-802c06) ------------------------------------------------------------------------------------------------------

OLD_STORY_ROUTES = {"stories:search", "stories:show", "stories:list-versions", "stories:list-evidence", "stories:next-steps", "stories:save-revision", "stories:set-rating", "stories:request-publish"}


def test_new_story_commands_are_signed_in_writes_or_operation_rows():
    for command in REGISTRY:
        if command.group == "stories" and command.route not in OLD_STORY_ROUTES and command.command != "list":   # list is the search slice's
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
    for command in REGISTRY:
        if command.group == "stories":
            assert command.schema_for(True) == command.schema_for(False), command.route
            assert not (command.operator_extra or command.operator_optional or command.operator_rules or command.cli_flag_aliases), command.route


def test_operator_write_stories_verbs_are_cli_only():
    from .command_registry import GRAMMAR, OPERATOR_WRITE
    from .mcp_tools import _runnable

    staff = StaffReads(client=object())
    operator_only = [verb for verb in GRAMMAR if verb.noun == "stories" and verb.lane == OPERATOR_WRITE]
    assert [verb.words for verb in operator_only] == ["stories save-revision-from-files", "stories backfill-checklists", "stories write-outline", "stories write-draft", "stories fire-triggers",
                                                      "stories assign-research", "stories repair-versions", "stories repair-image-paths", "stories backfill-reference-links"]
    assert not any(_runnable(verb, staff) for verb in operator_only)
    wrapped = [verb for verb in GRAMMAR if verb.noun == "stories" and verb.lane != OPERATOR_WRITE and verb.cli_function]
    assert not any(_runnable(verb, staff) for verb in wrapped)   # command-line wrappers (raise-rating-review) never run on the hosted tools
    assert all(_runnable(verb, staff) for verb in GRAMMAR if verb.noun == "stories" and verb.lane != OPERATOR_WRITE and not verb.cli_function)


def test_clear_rating_is_an_editorial_write_that_quotes_the_version_and_revision():
    from .command_registry import BY_PATH, EDITORIAL

    verb = BY_PATH[("stories", "clear-rating")]
    assert verb.lane == EDITORIAL and verb.access == "write"
    assert set(verb.command.schema_for(False)["required"]) == {"lineageId", "expectedCurrentVersionId", "expectedRevision"}
# --- references, knowledge and editorial operator commands (legacy-routes slice) -----------------------------------------------------------------------------
# The second words the old dispatch served for references and knowledge until this slice moved them (now grammar/references.py and grammar/knowledge.py).
OLD_REFERENCES_ROUTES = (
    "register", "link", "check-links", "request-delegation", "capture-transcripts", "repair-titles", "capture-thumbnails",
    "curate-recent", "summaries", "summarize", "summarize-batch", "summary-cleanup-legacy", "quality", "title-subtitle",
    "accept-linked", "audit", "auto-accept", "auto-section", "backfill-corpus-storage-paths", "backfill-feed-keys", "backfill-medium", "backfill-monitor-deliveries",
    "backfill-public-fields", "backfill-publication-dates", "backfill-reviewed-feed-key", "backfill-vote-details", "backfill-word-index",
    "create-doi-backfill-assignment", "create-from-catalog", "create-from-catalog-split", "create-identifier-backfill-assignment", "curate", "decide-relevance",
    "decide-site-sections", "doi-backfill-now", "duplicates", "enrich-images", "execute-doi-backfill", "execute-identifier-backfill", "export-analysis-manifest",
    "export-relevance-recording", "export-scope-training", "find-discover-citation-led", "find-fetch-pdf-queue", "find-fetch-url-text", "find-resolve-citation-stubs",
    "freeze-priming-cross-validation", "freeze-priming-held-out", "identifier-backfill-now", "label", "labels", "list-predictions", "make-catalog", "prepare-catalog",
    "process-accession-now", "process-attach-extracted-text", "process-create-accession-assignments", "process-dedupe-identifiers", "process-extract-text-now",
    "process-fetch-pdf-queue", "process-fetch-url-text", "process-filter-text", "process-generate-metadata", "process-recount-citation-counts", "process-status",
    "promote", "prove-priming", "prove-priming-cross-validated", "prove-site-sections", "queue-enrichment", "queue-predictions", "retire-citation-stubs",
    "retire-junk-suggestions", "review-classification", "review-curation", "suggest-links", "unlabel",
)
OLD_KNOWLEDGE_ROUTES = (
    "ontology", "query", "vector-index", "signals", "topics", "publish-run", "snapshot", "archive", "topic-config", "extract-entities", "cloud-run", "runs",
    "corpus", "entities", "clusters", "run", "wiki",
    "concepts import-types", "concepts backfill", "concepts migrate-concept-tags", "concepts label-backfill", "concepts labels", "concepts localize",
)


def test_every_former_legacy_word_has_a_home():
    """Each old word of the two groups is still a verb (or a sub-noun) under the same words, or has a Former that says where it went, or was retired on purpose."""
    from .command_registry import BY_PATH, FORMER_BY_WORDS

    assert len(OLD_REFERENCES_ROUTES) == 77 and len(OLD_KNOWLEDGE_ROUTES) == 23
    for group, words in (("references", OLD_REFERENCES_ROUTES), ("knowledge", OLD_KNOWLEDGE_ROUTES)):
        for word in words:
            old = (group, *word.split())
            at_path = any(path[:len(old)] == old for path in BY_PATH)
            former = any(key[:len(old)] == old for key in FORMER_BY_WORDS)
            assert at_path or former, f"papyrus {group} {word} is gone and has no Former"
    assert FORMER_BY_WORDS[("references", "request-delegation")].new == () and "retired" in FORMER_BY_WORDS[("references", "request-delegation")].note


def test_the_operator_commands_of_references_knowledge_and_guidelines_keep_every_flag_of_their_old_usage_line():
    from papyrus.operator.command_usage import usage_for_path
    from .command_registry import CLI_ANY, GRAMMAR, OPERATOR_WRITE

    wrapped = [verb for verb in GRAMMAR if verb.cli_function and verb.noun in ("references", "knowledge", "guidelines")]
    assert len(wrapped) >= 130
    for verb in wrapped:
        assert verb.lane in (OPERATOR_WRITE, CLI_ANY) and not verb.route
        entry = usage_for_path(list(verb.path))
        assert entry is not None and "papyrus " + verb.words in entry.render(), verb.words
        assert (entry.lane in ("editor", "both")) == (verb.lane == CLI_ANY) or entry.lane == "unverified", (verb.words, entry.lane)
# --- end references, knowledge and editorial operator commands ---


# --- the named staff tools are gone (step d) ----------------------------------------------------------------------------------------------------------

def test_card_commands_match_cards_ts():
    from pathlib import Path

    from .mcp_tools import CARD_COMMANDS

    text = (Path(__file__).resolve().parents[2] / "lib" / "mcp" / "cards.ts").read_text(encoding="utf-8")
    block = re.search(r"export const cardCommands = \[(.*?)\];", text, re.S).group(1)
    assert tuple(re.findall(r'"([^"]+)"', block)) == CARD_COMMANDS


def test_the_argv_the_card_sends_parse_in_the_grammar():
    from .command_grammar import Run, parse_command

    sent = [["stories", "show", "s1"], ["stories", "list-evidence", "s1"], ["stories", "next-steps", "s1"], ["references", "show", "r1"],
            ["reviews", "list", "--subject-type=story", "--subject-id=s1", "--state=open"], ["reviews", "show", "r1"],
            ["reviews", "answer", "r1", "--revision=2026-12-08T00:00:00Z", "--decision=approve", "--feedback=-starts with a dash"],
            ["references", "approve", "r1", "--version-id=v1", "--revision=t", "--note=-starts with a dash"],
            ["references", "reject", "r1", "--version-id=v1", "--revision=t", "--note=No"],
            ["references", "set-rating", "r1", "--version-id=v1", "--revision=t", "--stars=4"],
            ["stories", "set-rating", "s1", "--version-id=v1", "--revision=[\"t\",null]", "--stars=4"]]
    for argv in sent:
        parsed = parse_command(argv)
        assert isinstance(parsed, Run), argv
    words = {" ".join(argv[:2]) for argv in sent}
    from .mcp_tools import CARD_COMMANDS

    assert words == set(CARD_COMMANDS)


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
    "references:clear-rating": "reference_clear_rating", "stories:list-versions": "story_list_versions", "stories:save-revision": "story_save_revision",
    "stories:set-rating": "story_set_rating", "stories:list-evidence": "story_list_evidence", "stories:next-steps": "story_next_steps",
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
