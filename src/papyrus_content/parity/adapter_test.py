import io
import json
import sys
import threading
import types
from dataclasses import replace

import pytest

from .. import grammar_cli, proposals_commands
from ..command_registry import BY_PATH, BY_ROUTE, CLI_ANY, GRAMMAR, GROUPS, REGISTRY, TEXT_RENDERERS, Positional
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..grammar._wrapped import wrapped
from ..grammar.knowledge import _options
from ..graphql_authoring import caller_client, create_authoring_client
from . import ParityModule, ParityDeclarationError, install_handlers, merge
from .adapter import MAX_FILE_BYTES, PagingRule, module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

PERSON = Principal("staff", "ed@example.test")
FAKE_FUNCTIONS = "papyrus_content.parity_adapter_fake_functions"


class SignedInClient:
    def __init__(self, name, rows=()):
        self.name, self.rows = name, list(rows)
        self.tenant_id = None

    def graphql(self, query, variables):
        return {"listProposals": {"items": self.rows, "nextToken": None}}


ROWS = [{"id": "p1", "state": "draft", "kind": "rename", "createdAt": "2026-12-01", "title": "One"},
        {"id": "p2", "state": "editor_review", "kind": "merge", "createdAt": "2026-12-02", "title": "Two"}]


@pytest.fixture
def fake_functions(monkeypatch):
    module = types.ModuleType(FAKE_FUNCTIONS)

    def who(argv):
        print(f"client={create_authoring_client()[0].name} argv={argv}")

    def copy_file(argv):
        path = argv[argv.index("--source") + 1]
        out = argv[argv.index("--out") + 1]
        text = open(path, encoding="utf-8").read()
        open(out, "w", encoding="utf-8").write(text.upper())
        print("copied")

    def paged(argv):
        limit = int(argv[argv.index("--limit") + 1])
        start = int(argv[argv.index("--next-token") + 1]) if "--next-token" in argv else 0
        print(json.dumps({"items": list(range(start, start + limit)), "nextToken": str(start + limit)}))

    def failing(argv):
        print("partial")
        print("it broke", file=sys.stderr)
        return 3

    def slow(argv):
        threading.Event().wait(2)

    def bad_usage(argv):
        raise ValueError("needs --kind")

    for function in (who, copy_file, paged, failing, slow, bad_usage):
        setattr(module, function.__name__, function)
    monkeypatch.setitem(sys.modules, FAKE_FUNCTIONS, module)
    return module


def fake_verb(name, options, **fields):
    return wrapped("fakegroup", name, f"{FAKE_FUNCTIONS}:{name.replace('-', '_')}", "work", "Summary.", "Help.", lane="cli", writes=False, options=options, **fields)


PROPOSALS_FUNCTIONS = "papyrus_content.proposals_commands"
FIXTURE_WORD = {"list": "fixture-list-proposals", "show": "fixture-show-proposal", "move": "fixture-move-proposal"}
PROPOSAL_POSITIONAL = (Positional("proposal", "proposal-id"),)


def proposal_fixture_verb(name):
    """A wrapped verb built here over the real proposal functions, under a name no real verb has, so it stays wrapped however the real verbs move."""
    function = {"list": "list_proposals_command", "show": "show_proposal", "move": "move_proposal"}[name]
    options = {"list": _options(text="state", switch="json"), "show": _options(text="proposal", switch="json"),
               "move": _options(text="proposal to reason result", switch="json")}[name]
    positionals, required = ((), ()) if name == "list" else (PROPOSAL_POSITIONAL, ("proposal",) if name == "show" else ("proposal", "to"))
    return wrapped("readers", FIXTURE_WORD[name], f"{PROPOSALS_FUNCTIONS}:{function}", "Proposals", "Fixture.", "Usage: fixture.", lane=CLI_ANY,
                   writes=name == "move", options=options, positionals=positionals, required=required, note="")


def hosted_staff(client=None):
    return types.SimpleNamespace(client=client)


def cli_staff(client=None, **local_inputs):
    return types.SimpleNamespace(client=client, through="cli", local_inputs=local_inputs)


def run_move(move, staff, **arguments):
    return move.handler(staff, PERSON, **arguments)


def test_the_registered_command_is_built_from_the_options_positionals_and_required_of_the_wrapped_verb():
    original = proposal_fixture_verb("show")
    move = move_wrapped_verb(original, ParityDeclaration(least_role=EDITOR))
    assert move.command.route == "readers:fixture-show-proposal" and move.command.handler == "parity_wrapped_readers_fixture_show_proposal"
    assert set(move.command.required) == {"proposal"} and set(move.command.optional) == {"json"}
    assert move.command.writes == "reads" and move.verb.route == "readers:fixture-show-proposal" and not move.verb.cli_function
    assert [item.name for item in move.verb.positionals] == ["proposal"] and move.verb.required == ("proposal",)
    writes = move_wrapped_verb(proposal_fixture_verb("move"))
    assert writes.command.writes == "writes" and set(writes.command.required) == {"proposal", "to"}
    assert set(writes.command.optional) == {"reason", "result", "json"}


def test_a_flag_with_dashes_becomes_a_camel_case_argument_and_keeps_its_spelling(monkeypatch):
    verb = fake_verb("who", _options(text="main-site", switch="dry-run"))
    move = move_wrapped_verb(verb)
    monkeypatch.setitem(BY_ROUTE, move.command.route, move.command)
    assert set(move.command.optional) == {"mainSite", "dryRun"}
    assert move.verb.flag_spellings() == {"main-site": "mainSite", "dry-run": "dryRun"}


def test_a_moved_verb_replaces_the_wrapped_verb_and_runs_on_the_hosted_tools_with_the_callers_client(monkeypatch):
    original = proposal_fixture_verb("list")
    move = move_wrapped_verb(original, ParityDeclaration(least_role=EDITOR))
    module = ParityModule("fixture", *module_parts([move]))
    merged = merge((module,), registry=REGISTRY, grammar=(*GRAMMAR, original), groups=GROUPS)
    placed = next(verb for verb in merged.grammar if verb.words == "readers fixture-list-proposals")
    assert not placed.cli_function and placed.route == "readers:fixture-list-proposals" and placed.guide == original.guide
    assert sum(verb.words == "readers fixture-list-proposals" for verb in merged.grammar) == 1
    for command in merged.new_commands:
        monkeypatch.setitem(BY_ROUTE, command.route, command)

    class FixtureStaff(StaffReads):
        available_commands = frozenset({"readers fixture-list-proposals"})

    install_handlers(FixtureStaff, merged)
    staff = FixtureStaff(client=SignedInClient("alice", ROWS))
    answer = run_command(PERSON, placed, {"state": "draft"}, staff=staff)
    assert answer["exitCode"] == 0 and answer["text"] == "p1\tdraft\trename\t2026-12-01\tOne\n"
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run_command(PERSON, placed, {"nonsense": 1}, staff=staff)


def test_the_command_line_prints_the_same_bytes_as_the_function_did_before_the_move(monkeypatch, capsys):
    original = proposal_fixture_verb("list")
    before = SignedInClient("alice", ROWS)
    monkeypatch.setattr(proposals_commands, "create_authoring_client", lambda *a, **k: (before, {}))
    proposals_commands.list_proposals_command(["--state", "editor_review"])
    printed_before = capsys.readouterr().out
    assert printed_before == "p2\teditor_review\tmerge\t2026-12-02\tTwo\n"

    move = move_wrapped_verb(original, ParityDeclaration(least_role=EDITOR))
    module = ParityModule("fixture", *module_parts([move]))
    merged = merge((module,), registry=REGISTRY, grammar=(*GRAMMAR, original), groups=GROUPS)
    for command in merged.new_commands:
        monkeypatch.setitem(BY_ROUTE, command.route, command)
    placed = next(verb for verb in merged.grammar if verb.words == "readers fixture-list-proposals")
    monkeypatch.setattr(grammar_cli, "cli_runnable", lambda verb: True)
    monkeypatch.setattr(grammar_cli, "_site_for", lambda verb, site: None)
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: False)
    monkeypatch.setitem(BY_PATH, placed.path, placed)
    monkeypatch.setattr("papyrus_content.command_registry.GRAMMAR", merged.grammar, raising=False)
    for name, handler in merged.handlers.items():
        monkeypatch.setattr(StaffReads, name, handler, raising=False)
    monkeypatch.setattr(StaffReads, "available_commands", StaffReads.available_commands | {"readers fixture-list-proposals"})
    out = io.StringIO()
    code = grammar_cli.run(["readers", "fixture-list-proposals", "--state", "editor_review"], client=SignedInClient("alice", ROWS), out=out)
    assert code == 0 and out.getvalue() == printed_before
    assert "readers fixture-list-proposals" in TEXT_RENDERERS


def test_the_function_gets_the_caller_client_and_two_callers_never_share_one(fake_functions):
    move = move_wrapped_verb(fake_verb("who", {}))
    assert run_move(move, hosted_staff(SignedInClient("alice")))["text"] == "client=alice argv=[]\n"
    assert run_move(move, hosted_staff(SignedInClient("bob")))["text"] == "client=bob argv=[]\n"
    seen = {}

    def call(name):
        seen[name] = run_move(move, hosted_staff(SignedInClient(name)))["text"]

    threads = [threading.Thread(target=call, args=(name,)) for name in ("tenant-a", "tenant-b", "tenant-c")]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert seen == {name: f"client={name} argv=[]\n" for name in ("tenant-a", "tenant-b", "tenant-c")}


def test_the_seam_ends_with_the_call_and_never_reads_the_environment_inside_it(monkeypatch):
    sentinel = object()
    with caller_client(sentinel):
        assert create_authoring_client(tenant_id="other") == (sentinel, {})
    monkeypatch.setattr("papyrus_content.graphql_authoring.refuse_guest_auth", lambda *_: (_ for _ in ()).throw(RuntimeError("environment read")))
    with pytest.raises(RuntimeError, match="environment read"):
        create_authoring_client()


@pytest.mark.parametrize("flag", ["auth", "backend", "site", "tenant", "endpoint", "profile"])
def test_the_hosted_tools_refuse_the_flags_that_choose_a_sign_in(fake_functions, flag):
    move = move_wrapped_verb(fake_verb("who", {flag: {"type": "string"}}))
    with pytest.raises(InvalidArgument, match=f"--{flag} is not available") as refused:
        run_move(move, hosted_staff(SignedInClient("alice")), **{flag: "x"})
    assert refused.value.field == flag
    assert "--" + flag in run_move(move, cli_staff(SignedInClient("alice")), **{flag: "x"})["text"]


def test_an_exit_code_and_what_goes_to_standard_error_are_answered_on_the_hosted_tools(fake_functions):
    move = move_wrapped_verb(fake_verb("failing", {}))
    answer = run_move(move, hosted_staff(SignedInClient("a")))
    assert answer == {"text": "partial\n", "errorText": "it broke\n", "exitCode": 3, "ok": False}


def test_a_function_that_raises_surfaces_on_the_command_line_and_is_answered_plainly_on_the_hosted_tools(fake_functions):
    move = move_wrapped_verb(fake_verb("bad-usage", {}))
    with pytest.raises(ValueError, match="needs --kind"):
        run_move(move, cli_staff(SignedInClient("a")))
    with pytest.raises(InvalidArgument, match="needs --kind"):
        run_move(move, hosted_staff(SignedInClient("a")))


def test_json_output_is_answered_parsed_when_it_was_asked_for(fake_functions):
    move = move_wrapped_verb(fake_verb("paged", _options(positive="limit", switch="json")))
    answer = run_move(move, cli_staff(SignedInClient("a")), limit=2, json=True)
    assert answer["json"] == {"items": [0, 1], "nextToken": "2"} and "continueToken" not in answer


OPTIONS_WITH_FILES = _options(text="source out")


def files_move(**declaration):
    return move_wrapped_verb(fake_verb("copy-file", OPTIONS_WITH_FILES), ParityDeclaration(file_inputs={"sourceFile": "source"}, file_outputs={"outFile": "out"}, **declaration))


def test_a_file_input_arrives_as_body_or_a_named_argument_and_a_file_output_comes_back_in_the_answer(fake_functions):
    move = files_move()
    assert set(move.command.optional) == {"sourceFileText", "body"} and set(move.command.operator_extra) == {"sourceFile", "outFile"}
    assert run_move(move, hosted_staff(SignedInClient("a")), body="hello")["out"] == "HELLO"
    assert run_move(move, hosted_staff(SignedInClient("a")), sourceFileText="named")["out"] == "NAMED"


def test_on_the_command_line_the_function_reads_the_named_file_itself_and_the_answer_still_carries_the_output(fake_functions, tmp_path):
    source = tmp_path / "in.txt"
    source.write_text("abc", encoding="utf-8")
    answer = run_move(files_move(), cli_staff(SignedInClient("a"), sourceFile=str(source)))
    assert answer["out"] == "ABC" and answer["text"] == "copied\n"


def test_a_file_that_is_too_long_is_refused_on_the_hosted_tools(fake_functions):
    with pytest.raises(InvalidArgument, match="longer than"):
        run_move(files_move(), hosted_staff(SignedInClient("a")), body="x" * (MAX_FILE_BYTES + 1))


def test_a_file_flag_the_verb_does_not_declare_is_refused_when_the_move_is_built():
    with pytest.raises(ParityDeclarationError, match="does not declare"):
        move_wrapped_verb(fake_verb("who", {}), ParityDeclaration(file_inputs={"sourceFile": "source"}))


def test_a_function_that_pages_answers_one_bounded_batch_with_a_continue_token(fake_functions):
    move = move_wrapped_verb(fake_verb("paged", _options(positive="limit", text="next-token", switch="json")), paging=PagingRule(batch_size=3))
    first = run_move(move, hosted_staff(SignedInClient("a")), limit=100)
    assert json.loads(first["text"])["items"] == [0, 1, 2] and first["continueToken"] == "3"
    assert "continue with --after 3" in first["message"]
    second = run_move(move, hosted_staff(SignedInClient("a")), after="3")
    assert json.loads(second["text"])["items"] == [3, 4, 5] and second["continueToken"] == "6"
    unbounded = run_move(move, cli_staff(SignedInClient("a")), limit=5)
    assert len(json.loads(unbounded["text"])["items"]) == 5 and "continueToken" not in unbounded


def test_a_function_that_does_not_page_is_refused_as_too_long_on_the_hosted_tools(fake_functions):
    move = move_wrapped_verb(fake_verb("slow", {}), seconds_on_the_connector=0.05)
    with pytest.raises(Exception, match="ran too long"):
        run_move(move, hosted_staff(SignedInClient("a")))
    threading.Event().wait(2.2)


def test_an_instruction_quote_is_never_handed_to_the_function(fake_functions):
    move = move_wrapped_verb(fake_verb("who", {}))
    assert run_move(move, hosted_staff(SignedInClient("a")), onInstructionOf="Ada", quote="go")["text"] == "client=a argv=[]\n"


def test_an_admin_default_gate_still_applies_to_a_moved_verb(monkeypatch):
    original = proposal_fixture_verb("list")
    move = move_wrapped_verb(original)
    module = ParityModule("fixture", *module_parts([move]))
    merged = merge((module,), registry=REGISTRY, grammar=(*GRAMMAR, original), groups=GROUPS)
    assert merged.declarations["readers fixture-list-proposals"].least_role == ADMIN
    gated = merged.handlers[move.handler_name]
    with pytest.raises(ToolForbidden, match="admin group"):
        gated(types.SimpleNamespace(site_admin=False, client=None), PERSON)


def test_a_moved_verbs_help_does_not_send_people_to_aws_credentials():
    from papyrus_content.command_registry import EDITORIAL, GRAMMAR
    from papyrus_content.parity.adapter import COMMAND_LINE_ONLY_SENTENCES

    moved = [verb for verb in GRAMMAR if verb.lane == EDITORIAL and verb.words.startswith("system config ")]
    assert moved
    for verb in moved:
        assert not any(sentence in verb.help for sentence in COMMAND_LINE_ONLY_SENTENCES), verb.words
