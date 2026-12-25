import pytest

from .command_grammar import parse_command, tokenize
from .command_registry import GRAMMAR, PARITY, REGISTRY, STAFF
from features_backend.fixtures.tool_session import call_tool
from .command_runner import Principal, StaffReads, ToolForbidden, run_command
from .mcp_tools import list_tools

PRINCIPAL = Principal("staff", "someone", is_agent=True)
READER = Principal("reader", "someone", site_subject="reader-1")


class Recorder(StaffReads):
    """A staff adapter whose handlers only record the call they receive."""

    def __init__(self):
        super().__init__(client=object())
        self.calls = []
        self.site_names = frozenset({"news.example", "news-site"})
        self.site_admin = True


def _handler(name):
    def record(self, principal, *operation, **arguments):   # a command that runs a row of the operation table is handed (principal, the operation's name, the arguments)
        self.calls.append((name, operation[1] if operation else arguments))
        return {"handled": name}
    return record


for _command in REGISTRY:
    if _command.audience == STAFF:
        setattr(Recorder, _command.handler, _handler(_command.handler))


def run(staff, tool, **arguments):
    if tool == "papyrus_write":
        arguments.setdefault("provenance", {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Test",
                                           "agentProduct": "Test client", "modelName": "Test model", "modelVersionStatus": "unavailable"})
    return call_tool(PRINCIPAL, tool, arguments, staff=staff)


def names(staff):
    return [tool["name"] for tool in list_tools(PRINCIPAL, staff=staff)]


def test_staff_get_only_papyrus_and_papyrus_write():
    assert names(Recorder()) == ["papyrus", "papyrus_write"]
    with pytest.raises(ToolForbidden):
        call_tool(READER, "papyrus", {"command": "help"}, staff=None, reader=lambda event: {})
    assert "papyrus" not in [tool["name"] for tool in list_tools(READER, reader=lambda event: {})]


def test_papyrus_is_read_only_annotated_and_papyrus_write_is_not():
    tools = {tool["name"]: tool for tool in list_tools(PRINCIPAL, staff=Recorder())}
    assert tools["papyrus"]["annotations"] == {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
    assert tools["papyrus_write"]["annotations"]["readOnlyHint"] is False
    assert tools["papyrus_write"]["annotations"]["destructiveHint"] is True
    assert tools["papyrus"]["inputSchema"]["additionalProperties"] is False


def test_papyrus_write_is_not_listed_when_no_write_command_is_available():
    staff = Recorder()
    staff.available_commands = frozenset(verb.words for verb in GRAMMAR if verb.route and verb.access == "read" and verb.command.audience == STAFF)
    assert names(staff) == ["papyrus"]
    assert "papyrus_write" not in names(staff)


def test_papyrus_refuses_a_write_and_names_papyrus_write():
    staff = Recorder()
    answer = run(staff, "papyrus", command="references approve r1 --version-id v --revision t")
    assert answer["ok"] is False
    assert answer["error"]["code"] == "wrong_tool"
    assert answer["error"]["message"] == "papyrus references approve writes. Run it with papyrus_write."
    assert answer["error"]["usage"].startswith("papyrus references approve <id>")
    assert staff.calls == []


def test_the_wrong_tool_is_named_before_missing_flags_are():
    staff = Recorder()
    answer = run(staff, "papyrus", command="stories set-rating story-1 --stars 3")
    assert answer["error"]["code"] == "wrong_tool" and "Run it with papyrus_write." in answer["error"]["message"]
    assert run(staff, "papyrus_write", command="stories show")["error"]["code"] == "wrong_tool"
    assert run(staff, "papyrus", command="stories set-rating story-1")["error"]["code"] == "wrong_tool"
    assert staff.calls == []


def test_papyrus_write_refuses_a_read_and_names_papyrus():
    answer = run(Recorder(), "papyrus_write", command="stories show s1")
    assert (answer["error"]["code"], answer["error"]["message"]) == ("wrong_tool", "papyrus stories show reads. Run it with papyrus.")


def test_help_and_guide_answer_on_both_tools():
    for tool in ("papyrus", "papyrus_write"):
        assert run(Recorder(), tool, command="help")["result"]["text"].startswith("Papyrus: one command per call.")
        assert run(Recorder(), tool)["ok"] is True
        assert {topic["name"] for topic in run(Recorder(), tool, command="guide --list")["result"]["topics"]} >= {"getting-started"}
        assert run(Recorder(), tool, argv=["guide", "getting-started"])["result"]["topic"] == "getting-started"
        assert run(Recorder(), tool, command="stories show --help")["result"]["text"].startswith("papyrus stories show <id>")


def _example_run(verb):
    return parse_command(tokenize(verb.examples[0]), body="Story text" if verb.body else None)


VERBS_RUN_THROUGH_THE_PARITY_ADAPTER = frozenset(PARITY.declarations)   # their handlers answer {text, exitCode}; parity/A*_test.py proves both surfaces agree


@pytest.mark.parametrize("verb", [verb for verb in GRAMMAR if verb.route and not verb.cli_function and verb.words not in VERBS_RUN_THROUGH_THE_PARITY_ADAPTER], ids=lambda verb: verb.words)   # a command-line command wraps a function (or has no registered command) and is never a hosted command
def test_each_verb_calls_the_same_handler_with_the_same_arguments_through_the_tool_and_run_command(verb):
    if verb.lane != "editorial":   # references and knowledge (PPY-617c64, PPY-08bb30): an operator verb runs on the command line only
        pytest.skip("an operator verb is not offered over MCP")
    arguments = _example_run(verb).arguments
    if verb.lane != "editorial":   # a command-line-only verb: neither hosted tool runs it
        refused = run(Recorder(), "papyrus_write", command=verb.examples[0], **({"body": "Story text"} if verb.body else {}))
        assert refused["ok"] is False and refused["error"]["code"] == "unavailable"
        return
    unified, direct = Recorder(), Recorder()
    tool = "papyrus" if verb.access == "read" else "papyrus_write"
    answer = run(unified, tool, command=verb.examples[0], **({"body": "Story text"} if verb.body else {}))
    run_command(PRINCIPAL, verb, arguments, staff=direct)
    answer = {key: value for key, value in answer.items() if key != "hints"}   # hints are advice beside the result
    answer["result"].pop("receipt", None)   # a guidance read adds its receipt (hints/receipts.py)
    assert answer == {"ok": True, "result": {"handled": verb.command.handler}}
    assert unified.calls == direct.calls == [(verb.command.handler, arguments)]


def test_approve_and_reject_send_accept_and_reject_to_the_decide_handler():
    staff = Recorder()
    run(staff, "papyrus_write", command="references approve r1 --version-id v --revision t")
    run(staff, "papyrus_write", argv=["references", "reject", "r1", "--version-id", "v", "--revision", "t", "--note", "no"])
    assert [(name, arguments["decision"]) for name, arguments in staff.calls] == [("reference_approve", "accept"), ("reference_reject", "reject")]


def test_a_command_not_in_available_commands_is_unavailable():
    staff = Recorder()
    staff.available_commands = frozenset(staff.available_commands - {"stories save-revision", "stories save-revision-from-files", "references search"})   # the second is command line only (hosted_commands)
    answer = run(staff, "papyrus_write", command="stories save-revision s1 --version-id v --reason r", body="x")
    assert (answer["error"]["code"], answer["error"]["message"]) == ("unavailable", "papyrus stories save-revision is not available on this site.")
    assert run(staff, "papyrus", command="references search x")["error"]["code"] == "unavailable"
    text = run(staff, "papyrus", command="stories --help")["result"]["text"]
    assert "save-revision" not in text and "request-publish" in text
    assert "search" not in run(staff, "papyrus", command="references --help")["result"]["text"]
    assert staff.calls == []


def test_parse_errors_use_the_envelope_with_usage():
    answer = run(Recorder(), "papyrus", command="stories shw s1")
    assert answer["ok"] is False and set(answer["error"]) == {"code", "message", "usage"}
    assert answer["error"]["code"] == "unknown_command" and answer["error"]["usage"].startswith("papyrus stories <")
    assert run(Recorder(), "papyrus", command="stories show")["error"]["message"] == "Missing <id>."


def test_command_and_argv_together_and_unknown_input_keys_are_invalid_requests():
    for arguments in ({"command": "help", "argv": ["help"]}, {"command": "help", "tenant": "x"}, {"command": 3}, {"argv": [1]}, {"site": ""}, {"body": 5}):
        answer = run(Recorder(), "papyrus", **arguments)
        assert answer["error"]["code"] == "invalid_request", arguments
        assert answer["error"]["usage"] == "papyrus help"
    assert call_tool(PRINCIPAL, "papyrus", [], staff=Recorder())["error"]["code"] == "invalid_request"


def test_site_must_match_the_server_site():
    staff = Recorder()
    assert run(staff, "papyrus", command="stories show s1", site="News.Example.")["ok"] is True
    assert run(staff, "papyrus", command="stories show s1 --site news-site")["ok"] is True
    other = run(staff, "papyrus", command="stories show s1", site="other.example")
    assert (other["error"]["code"], other["error"]["message"]) == ("unknown_site", "This server serves news-site only; omit --site.")
    staff.site_names = frozenset()
    assert run(staff, "papyrus", command="help --site x")["error"]["message"] == "This server serves one site; omit --site."


def test_a_failure_from_the_site_carries_the_commands_usage_line():
    class Stale(Recorder):
        def reference_approve(self, principal, **arguments):
            raise ValueError("stale_revision: changed")

    with pytest.raises(ValueError) as raised:
        run(Stale(), "papyrus_write", command="references approve r1 --version-id v --revision t")
    assert raised.value.papyrus_usage.startswith("papyrus references approve <id> --version-id VALUE")


def test_tool_descriptions_stay_within_the_layer_0_budget():
    for tool in list_tools(PRINCIPAL, staff=Recorder()):
        if tool["name"] in ("papyrus", "papyrus_write"):
            assert len(tool["description"].split()) <= 270, tool["name"]   # each group adds a summary to the description: 200 words fitted the first ten groups, the four visual and system groups add about 28, files about 11, and the session, editions and readers groups about 21
    papyrus = next(tool for tool in list_tools(PRINCIPAL, staff=Recorder()) if tool["name"] == "papyrus")
    assert "knowledge (Concepts, sections, doctrine and relations)" in papyrus["description"]


# --- sites list and today (PPY-ad528a) ---------------------------------------------------------------------------------------------------------

def test_sites_list_returns_the_one_server_site():
    from .navigation_commands import SiteEntry

    staff = Recorder()
    staff.sites_list = lambda principal: {"sites": [SiteEntry("news", "The News", "news.example", "editor", True).card()], "count": 1}
    answer = run(staff, "papyrus", command="sites list")
    assert answer == {"ok": True, "result": {"count": 1, "sites": [{"id": "news", "name": "The News", "domain": "news.example", "role": "editor", "default": True, "signedIn": True}]}}
    assert run(staff, "papyrus", command="sites list", site="other.example")["error"]["code"] == "unknown_site"


def test_today_runs_through_the_read_tool():
    staff = Recorder()
    assert run(staff, "papyrus", argv=["today", "--day", "2026-12-07", "--time-zone", "UTC", "--runs"])["result"] == {"handled": "today"}
    assert staff.calls == [("today", {"day": "2026-12-07", "timeZone": "UTC", "runs": True})]
    assert run(staff, "papyrus_write", command="today")["error"]["code"] == "wrong_tool"


def test_new_commands_are_listed_in_help_and_have_no_tool_of_their_own():
    assert names(Recorder()) == ["papyrus", "papyrus_write"]
    text = run(Recorder(), "papyrus", command="help")["result"]["text"]
    assert "  today " in text and "  sites " in text


# --- the system reads, the operator commands and the commands the hosted tools cannot run (PPY-9ee137, PPY-7f1d9e) ------------------------------------

def test_system_read_is_forbidden_for_an_editor_and_names_the_admin_group():
    staff = Recorder()
    staff.site_admin = False
    answer = run(staff, "papyrus", command="system config show")
    assert answer["ok"] is False and answer["error"]["code"] == "forbidden"
    assert "site's admin group (admin)" in answer["error"]["message"] and answer["error"]["usage"] == "papyrus system config show"
    assert staff.calls == []


def test_system_read_runs_for_an_admin_on_papyrus_only():
    staff = Recorder()
    assert run(staff, "papyrus", command="system deployments show --limit 3") == {"ok": True, "result": {"handled": "system_deployments_status"}}
    assert staff.calls == [("system_deployments_status", {"limit": 3})]
    refused = run(staff, "papyrus_write", command="system config show")
    assert refused["error"]["code"] == "wrong_tool" and refused["error"]["message"] == "papyrus system config show reads. Run it with papyrus."


def test_system_group_shows_an_editor_only_the_parity_verbs_declared_for_editors():
    from .parity import EDITOR

    editor = Recorder()
    editor.site_admin = False
    editor_system_verbs = {words for words, declaration in PARITY.declarations.items() if words.startswith("system ") and declaration.least_role == EDITOR}
    text = run(editor, "papyrus", command="help")["result"]["text"]
    description = next(tool for tool in list_tools(PRINCIPAL, staff=editor) if tool["name"] == "papyrus")["description"]
    assert ("  system " in text) == bool(editor_system_verbs) == ("system (" in description)
    assert run(editor, "papyrus", command="system deployments show")["error"]["code"] in ("forbidden", "unavailable")
    assert not editor_system_verbs or run(editor, "papyrus", command="system --help")["ok"] is True
    assert editor_system_verbs or run(editor, "papyrus", command="system --help")["error"]["code"] == "unavailable"
    admin = Recorder()
    assert "  system " in run(admin, "papyrus", command="help")["result"]["text"]
    text = run(admin, "papyrus", command="system --help")["result"]["text"]
    assert "deployments show" in text and "pages rerender" not in text   # the operator commands are never offered over the tools


def test_operator_verbs_are_cli_only():
    staff = Recorder()
    answer = run(staff, "papyrus_write", command="system pages rerender --all")
    assert answer["ok"] is False and answer["error"]["code"] == "unavailable"
    shown = run(staff, "papyrus", command="system site copy --help")["result"]   # its help says why it is not offered here (help_context.py)
    assert shown["context"][0]["code"] == "command_line_only"
    assert staff.calls == []


def test_hosted_unavailable_verbs_are_unavailable():
    from .staff_visuals import HOSTED_UNAVAILABLE_COMMANDS, IMAGE_ROUND_COMMANDS

    staff = Recorder()
    staff.available_commands = frozenset(staff.available_commands - HOSTED_UNAVAILABLE_COMMANDS - IMAGE_ROUND_COMMANDS)   # a site whose rounds are not wired
    assert run(staff, "papyrus_write", command="images generate --use cover --brief x")["error"]["code"] == "unavailable"
    assert run(staff, "papyrus", command="figures render ./folder")["error"]["code"] == "unavailable"
    text = run(staff, "papyrus", command="images --help")["result"]["text"]
    assert "candidates" in text and "generate" not in text and "apply" in text
    assert "check" in run(staff, "papyrus", command="figures --help")["result"]["text"]
    assert "check-files" not in run(staff, "papyrus", command="guidelines --help")["result"]["text"]
    assert staff.calls == []


def test_a_story_command_has_no_tool_name_and_runs_by_its_words():
    from .command_runner import ToolForbidden

    staff = Recorder()
    with pytest.raises(ToolForbidden):
        call_tool(PRINCIPAL, "stories_create", {"title": "x"}, staff=staff)
    assert staff.calls == []
    assert run(staff, "papyrus_write", command='stories create --title "x"')["ok"] is True
    assert staff.calls == [("story_create", {"title": "x"})]


# --- the card's commands and the removed named tools (step d) --------------------------------------------------------------------------------------

def test_a_staff_call_to_a_removed_named_tool_is_forbidden_and_names_the_two_tools():
    with pytest.raises(ToolForbidden, match="papyrus and papyrus_write"):
        call_tool(PRINCIPAL, "stories_show", {"lineageId": "s1"}, staff=Recorder())


def test_meta_names_the_view_and_carries_the_runnable_view_commands_for_the_verbs_that_name_one():
    from .mcp_tools import VIEW_COMMAND_WORDS

    staff = Recorder()
    for command, view in (("stories show s1", "story"), ("references show r1", "reference"), ("today", "queue"), ("reviews list --subject-type story --subject-id s1", "queue")):
        meta = {}
        assert call_tool(PRINCIPAL, "papyrus", {"command": command}, staff=staff, meta=meta)["ok"] is True, command
        assert meta == {"papyrus": {"view": view, "availableCommands": list(VIEW_COMMAND_WORDS)}}, command
    for command in ("stories evidence list s1", "stories versions list s1", "help"):
        meta = {}
        call_tool(PRINCIPAL, "papyrus", {"command": command}, staff=staff, meta=meta)
        assert meta == {}, command
    meta = {}
    call_tool(PRINCIPAL, "papyrus", {"command": "stories show"}, staff=staff, meta=meta)   # a refused command adds nothing
    assert meta == {}


def test_the_card_commands_list_only_what_the_site_runs():
    staff = Recorder()
    staff.available_commands = frozenset(staff.available_commands - {"references approve", "reviews answer", "stories evidence list"})
    meta = {}
    call_tool(PRINCIPAL, "papyrus", {"command": "stories show s1"}, staff=staff, meta=meta)
    offered = meta["papyrus"]["availableCommands"]
    assert "references approve" not in offered and "reviews answer" not in offered and "stories evidence list" not in offered
    assert {"stories show", "references reject", "stories set-rating"} <= set(offered)


def test_a_guide_is_listed_and_served_only_where_the_site_offers_the_commands_it_teaches():
    staff = Recorder()
    staff.available_commands = frozenset(words for words in staff.available_commands if not words.startswith("reviews "))
    listed = {topic["name"] for topic in run(staff, "papyrus", command="guide --list")["result"]["topics"]}
    assert "answer-reviews" not in listed and {"getting-started", "curate-references", "revise-story"} <= listed
    refused = run(staff, "papyrus", command="guide answer-reviews")
    assert refused["error"]["code"] == "unavailable" and refused["error"]["usage"] == "papyrus guide --list"
    assert run(staff, "papyrus", command="guide curate-references")["result"]["topic"] == "curate-references"
    assert run(Recorder(), "papyrus", command="guide answer-reviews")["result"]["topic"] == "answer-reviews"


def test_the_write_tools_description_names_only_verbs_that_exist_and_write():
    from .command_registry import BY_PATH
    from .mcp_tools import WRITE_EXAMPLES

    staff = StaffReads(client=object())
    staff.available_commands = frozenset(verb.words for verb in GRAMMAR if verb.route)
    description = next(tool["description"] for tool in list_tools(Principal("staff", "x", is_agent=True), staff=staff) if tool["name"] == "papyrus_write")
    examples = WRITE_EXAMPLES.split(", ")
    assert examples and all(words in description for words in examples)
    assert all(BY_PATH[tuple(words.split())].access == "write" for words in examples)


def test_a_verb_that_names_a_view_names_one_the_registry_serves():
    from .mcp_tools import VIEW_COMMANDS, VIEW_VERBS

    assert {" ".join(path): view for path, view in VIEW_VERBS.items()} == {"stories show": "story", "references show": "reference", "today": "queue", "reviews list": "queue", "files request": "upload", "stories preview show": "preview"}
    assert set(VIEW_VERBS.values()) == set(VIEW_COMMANDS)
