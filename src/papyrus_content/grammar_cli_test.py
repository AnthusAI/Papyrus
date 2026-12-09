from features_backend.fixtures.tool_session import call_tool as configured_tool
import dataclasses
import io
import json
import sys

import pytest

from . import grammar_cli, grammar_help, command_runner, mcp_tools, navigation_commands, site_selection
from .cli_user_auth import SiteRequired
from .command_grammar import CommandLineError, Run, parse_command, tokenize, usage_line
from .command_registry import (
    BY_PATH, CLI_GROUPS, FORMER_BY_WORDS, GENERATED_CLI_ROUTES, GRAMMAR, GRAMMAR_CLI_ROUTES, OPERATOR_WRITE, Former, Positional, Verb,
)
from .navigation_commands import SiteEntry

OVERVIEW = {
    "state": "ready", "asOf": "2026-12-07T09:00:00Z", "day": "2026-12-07", "timeZone": "UTC", "timeZoneNote": None, "waiting": [], "goingOut": [],
    "attention": [], "due": [], "overdue": [], "didNotRun": [], "sends": [],
    "rows": [{"key": "responsibility:edit", "kind": "responsibility", "title": "Editing", "automationIds": [], "reasons": {}, "costUsd": 0.5, "costKnownRuns": 1,
              "costUnknownRuns": 0, "counts": {"acted": 1, "nothing": 0, "asked": 0, "failed": 0, "unknown": 0, "notFinished": 0, "beforeOutcomes": 0},
              "runs": [{"runId": "run-1", "requestedAt": "2026-12-07T08:00:00Z", "outcomeShown": "Did it", "costUsd": 0.5, "error": None}]}],
    "totals": {"runs": 1, "counts": {"acted": 1, "nothing": 0, "asked": 0, "failed": 0, "unknown": 0, "notFinished": 0, "beforeOutcomes": 0}, "costUsd": 0.5,
               "costKnownRuns": 1, "costUnknownRuns": 0},
}


class Client:
    def __init__(self, overview=OVERVIEW):
        self.overview = overview
        self.queries = []

    def graphql(self, query, variables=None):
        self.queries.append(variables)
        return {"todayOverview": json.dumps(self.overview)}


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    monkeypatch.setenv("PAPYRUS_SITE", "")       # restored (removed) after the test, whatever the front end sets
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_ENDPOINT", raising=False)


def run(*args, client=None, **options):
    out, err = io.StringIO(), io.StringIO()
    status = grammar_cli.run(list(args), client=client, out=out, err=err, **options)
    return status, out.getvalue(), err.getvalue()


def with_verb(monkeypatch, verb):
    """Offer a made-up verb to the parser, the help and the hosted tool."""
    from . import command_grammar

    monkeypatch.setitem(BY_PATH, verb.path, verb)
    for module in (command_grammar, grammar_help, mcp_tools):
        monkeypatch.setattr(module, "GRAMMAR", (*GRAMMAR, verb))


def test_the_grammar_claims_help_guide_and_migrated_groups_only():
    assert all(grammar_cli.claims(line) for line in ([], ["help"], ["--help"], ["-h"], ["guide", "--list"], ["today"], ["sites", "list"], ["help", "references"]))
    assert not any(grammar_cli.claims(line) for line in (["--version"],))
    # The session commands, and the words the operator and session slice moved, are the grammar's (the old words get a hint).
    assert all(grammar_cli.claims(line) for line in (["doctor"], ["login", "x"], ["whoami", "--no-renew"], ["auth", "status"], ["pod", "check", "x"], ["analysis", "run-now"]))
    # references, knowledge and editorial have no old routes left: every word of theirs is a verb or a Former, so the grammar answers it.
    assert all(grammar_cli.claims(line) for line in (["references", "register"], ["references", "list-duplicates"], ["knowledge", "entities", "rename"], ["editorial", "pack"], ["editorial"]))
    # The ranked list and search verbs run through the grammar although their groups have not moved (PPY-388a28).
    assert all(grammar_cli.claims(line) for line in (["stories", "list"], ["stories", "search", "school", "board"], ["references", "list", "--json"], ["references", "search", "x"]))
    assert grammar_cli.claims(["stories", "pull"]) and grammar_cli.claims(["stories", "export-files", "--story", "s1"])   # stories has moved whole: its old words are Formers
    # The remaining editorial groups (PPY-e509d3): a moved group, a verb of a group that has not moved, and a removed first word that only a Former names.
    assert all(grammar_cli.claims(line) for line in (["ideas", "write-digest"], ["readers", "list-proposals"], ["stories", "suggest-rating", "s"], ["ratings", "confirm"], ["sections"]))
    assert grammar_cli.claims(["--json", "today"]) and grammar_cli.claims(["today", "--body-file", "x.md"])


def test_bare_papyrus_prints_layer_1_then_the_signing_in_notes_with_no_group_left_outside_the_grammar():
    status, out, _ = run()
    lines = out.splitlines()
    assert status == 0 and lines[0].startswith("Papyrus: one command per line: papyrus <group>")
    assert "  today " in out and "  sites " in out and "  login " in out and "  references " in out and "  knowledge " in out and "  guidelines " in out
    assert "Not yet in the new grammar" not in out and "  editorial " not in out and "  analysis " not in out
    assert "Signing in (which lane a command calls the site with):" in out and "Backend selection:" in out


def test_help_for_a_word_that_is_no_group_any_more_says_so():
    with pytest.raises(ValueError, match="Unsupported papyrus group: editorial"):
        run("help", "editorial")


def test_group_and_command_help_use_the_cli_surface_wording():
    status, out, _ = run("sites", "--help")
    assert status == 0 and "list  [read]" in out
    status, out, _ = run("today", "--help")
    assert out.splitlines()[0] == "papyrus today [--day VALUE] [--time-zone VALUE] [--runs] [--attention-limit N] [--attention-next-token VALUE]"
    assert out.splitlines()[1] == "[read] Reads only. Lane: editorial."
    assert "Run with papyrus." not in out and "--time-zone" in out
    assert "Papyrus: one command per call" not in run("help")[1]
    mcp = grammar_help.render_help(("today",), lambda verb: True)
    assert "[read] Run with papyrus. Lane: editorial." in mcp


def test_the_body_argument_is_worded_for_a_shell_on_the_cli_and_for_the_tool_on_mcp():
    verb = BY_PATH[("stories", "save-revision")]
    assert "(or --body-file PATH; - reads standard input)" in grammar_help.render_help(verb.path, lambda v: True, surface="cli")
    assert "(or the tool's body field)" in grammar_help.render_help(verb.path, lambda v: True)
    assert "Changes the site. Lane: editorial." in grammar_help.render_help(verb.path, lambda v: True, surface="cli")


def test_guide_lists_new_topics_and_older_tasks_and_prints_either():
    status, out, _ = run("guide")
    assert status == 0 and "Workflow guides" in out and "getting-started" in out and "Older task recipes" in out and "file-reference" in out
    assert run("guide", "--list")[1] == out
    assert run("guide", "getting-started")[1].startswith("# ")
    assert run("guide", "tag-and-link")[1].startswith("## Tag and link")
    status, _, err = run("guide", "no-such-task")
    assert status == 2 and "No guide named 'no-such-task'" in err and "file-reference" in err


def test_guide_topic_names_do_not_collide():
    from . import agent_guide

    assert {topic["name"] for topic in grammar_help.guide_topics()}.isdisjoint(name for name, _, _ in agent_guide.sections())


def test_json_prints_the_same_envelope_as_the_papyrus_tool():
    status, out, _ = run("today", "--json", client=Client())
    assert status == 0
    staff = command_runner.StaffReads(Client())
    tool = configured_tool(command_runner.Principal("staff", "x", is_agent=True), "papyrus", {"command": "today"}, staff=staff)
    assert json.loads(out) == tool == {"ok": True, "result": {**OVERVIEW, "attentionCount": 0, "rows": [{k: v for k, v in OVERVIEW["rows"][0].items() if k != "runs"}]}}
    status, out, _ = run("help", "--json")
    assert json.loads(out)["result"]["text"].startswith("Papyrus: one command per line")
    assert "topics" in json.loads(run("guide", "--json")[1])["result"]


def test_text_output_uses_the_verb_renderer_or_json(monkeypatch):
    status, out, _ = run("today", client=Client())
    assert status == 0 and out.startswith("TODAY · 2026-12-07 (UTC)") and "run\t" not in out
    assert "run\tEditing" in run("today", "--runs", client=Client())[1]
    monkeypatch.setattr(grammar_cli, "TEXT_RENDERERS", {})
    assert json.loads(run("today", client=Client())[1])["state"] == "ready"


def test_parse_errors_exit_2_with_the_usage_line():
    status, out, err = run("today", "--dya", "2026-12-07", client=Client())
    assert status == 2 and out == "" and "Unknown flag '--dya'. Did you mean '--day'?" in err and "Usage: papyrus today [--day VALUE]" in err
    status, out, _ = run("today", "--dya", "x", "--json", client=Client())
    assert status == 2 and json.loads(out)["error"]["code"] == "unknown_flag"
    assert run("today", "--body-file", client=Client())[0] == 2


def test_site_flag_after_the_command_conflicting_with_PAPYRUS_SITE_is_refused(monkeypatch):
    monkeypatch.setenv("PAPYRUS_SITE", "a.example")
    status, _, err = run("today", "--site", "b.example", client=Client())
    assert status == 2 and "name different sites" in err


def _entries(*names):
    return [SiteEntry(name, name, f"{name}.example", "editor", index == 0) for index, name in enumerate(names)]


def test_several_signed_in_sites_and_no_site_is_refused_with_the_list(monkeypatch):
    def choose():
        raise SiteRequired("Several sites are signed in", ["a.example", "b.example"])

    monkeypatch.setattr(site_selection, "choose", choose)
    status, _, err = run("today")
    assert status == 2 and "You can work on 2 sites; name one with --site: a.example, b.example." in err and "papyrus today [--day VALUE]" in err and "--site <site>" in err
    status, out, _ = run("today", "--json")
    assert json.loads(out)["error"]["code"] == "site_required"


def test_site_may_be_named_by_id_or_domain(monkeypatch):
    from . import graphql_authoring

    monkeypatch.setattr(navigation_commands, "cli_site_entries", lambda: _entries("alpha", "beta"))
    monkeypatch.setattr(site_selection, "choose", lambda: None)
    client = Client()
    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda *a, **k: (client, {}))
    import os

    for name in ("beta", "beta.example", "https://beta.example"):
        monkeypatch.setenv("PAPYRUS_SITE", "")
        assert run("today", "--site", name)[0] == 0
        assert os.environ["PAPYRUS_SITE"] == "beta.example"


def test_unknown_site_names_the_signed_in_sites(monkeypatch):
    monkeypatch.setattr(navigation_commands, "cli_site_entries", lambda: _entries("alpha", "beta"))
    status, _, err = run("today", "--site", "gamma")
    assert status == 2 and "You are not signed in to gamma. Signed in: alpha.example, beta.example. Run papyrus login gamma." in err and "papyrus sites list" in err


@pytest.mark.parametrize("lane", ["user", "iam"])
def test_editorial_verbs_run_with_a_non_operator_principal_on_either_lane(monkeypatch, lane):
    seen = []
    monkeypatch.setattr(command_runner.StaffReads, "today", lambda self, principal, **arguments: seen.append(principal) or OVERVIEW)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", lane)
    assert run("today", client=Client())[0] == 0
    assert seen[0].is_operator is False and seen[0].kind == "staff"


def test_an_operator_write_verb_needs_auth_iam(monkeypatch):
    verb = Verb("", "sites", "tidy", "Discover", "Tidy up.", "Tidies the runs.", ("papyrus sites tidy",), lane=OPERATOR_WRITE,
                cli_function="papyrus_content.grammar_cli_test:wrapped")
    with_verb(monkeypatch, verb)
    status, _, err = run("sites", "tidy", client=Client())
    assert status == 1 and "papyrus sites tidy is an operator command. Run it with AWS credentials: papyrus --auth iam sites tidy" in err
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    wrapped.seen.clear()
    assert run("sites", "tidy", "--dry-run", "x", client=Client())[0] == 3
    assert wrapped.seen == [["--dry-run", "x"]]
    # --help answers with the verb's help before sign-in and never reaches the function (mutations write by default, and most functions do not read --help)  (PPY-50ce3b)
    wrapped.seen.clear()
    status, out, _ = run("sites", "tidy", "--dry-run", "--help", client=Client())
    assert status == 0 and "Tidies the runs." in out and wrapped.seen == []
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH")
    assert "Tidies the runs." in run("sites", "tidy", "--help", client=Client())[1]


def test_a_command_line_command_keeps_json_and_body_file_as_its_own_words(monkeypatch):
    verb = Verb("", "sites", "tidy", "Discover", "Tidy up.", "Tidies the runs.", ("papyrus sites tidy",), lane=OPERATOR_WRITE, cli_function="papyrus_content.grammar_cli_test:wrapped")
    with_verb(monkeypatch, verb)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    wrapped.seen.clear()
    assert run("sites", "tidy", "--json", "--body-file", "words.txt", "--file", "x", client=Client())[0] == 3
    assert wrapped.seen == [["--json", "--body-file", "words.txt", "--file", "x"]]


def wrapped(argv):
    wrapped.seen.append(argv)
    return 3


wrapped.seen = []


def test_a_cli_function_verb_has_help_and_is_never_a_hosted_command(monkeypatch):
    verb = Verb("", "sites", "tidy", "Discover", "Tidy up.", "Tidies the runs.", ("papyrus sites tidy --all",), lane=OPERATOR_WRITE,
                cli_function="grammar_cli_test:wrapped")
    with_verb(monkeypatch, verb)
    assert verb.access == "write" and usage_line(verb) == "papyrus sites tidy [FLAGS...]"
    text = grammar_help.render_help(verb.path, lambda v: True, surface="cli")
    assert "Lane: operator-write (AWS credentials: papyrus --auth iam)." in text and "Flags: run with --help." in text and "papyrus sites tidy --all" in text
    parsed = parse_command(["sites", "tidy", "--help", "-x"], cli=True)
    assert isinstance(parsed, Run) and parsed.arguments == {"argv": ["--help", "-x"]}
    staff = command_runner.StaffReads(object())
    assert not mcp_tools._runnable(verb, staff)
    answer = configured_tool(command_runner.Principal("staff", "x", is_agent=True), "papyrus_write", {"command": "sites tidy"}, staff=staff)
    assert answer["ok"] is False and answer["error"]["code"] == "unavailable"
    assert "tidy" not in configured_tool(command_runner.Principal("staff", "x", is_agent=True), "papyrus", {"command": "sites --help"}, staff=staff)["result"]["text"]


def test_a_cli_function_runs_with_the_module_relative_to_papyrus_content(monkeypatch):
    verb = Verb("", "sites", "tidy", "Discover", "Tidy up.", "Tidies.", ("papyrus sites tidy",), lane=OPERATOR_WRITE, cli_function="grammar_cli_test:wrapped")
    with_verb(monkeypatch, verb)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    monkeypatch.setitem(sys.modules, "papyrus_content.grammar_cli_test", sys.modules[__name__])
    assert run("sites", "tidy", "a", client=Client())[0] == 3


def test_cli_flags_are_accepted_on_the_cli_only(monkeypatch):
    from .command_registry import BY_ROUTE

    real = BY_PATH[("stories", "set-rating")]
    monkeypatch.setitem(BY_ROUTE, real.route, dataclasses.replace(real.command, operator_extra={"verbose": {"type": "boolean"}}))
    verb = dataclasses.replace(real, cli_flags={"verbose": "verbose"})
    with_verb(monkeypatch, verb)
    line = ["stories", "set-rating", "s1", "--version-id", "v", "--revision", "r", "--stars", "3", "--verbose"]
    assert parse_command(line, cli=True).arguments["verbose"] is True
    with pytest.raises(CommandLineError) as refused:
        parse_command(line)
    assert refused.value.code == "unknown_flag"
    assert "[--verbose]" in usage_line(verb, cli=True) and "--verbose" not in usage_line(verb)
    assert "--verbose  true or false, optional (command line only, never the hosted tools)" in grammar_help.render_help(verb.path, lambda v: True, surface="cli")
    assert "--verbose" not in grammar_help.render_help(verb.path, lambda v: True)


def test_an_optional_variadic_positional_is_bracketed_and_may_be_left_out(monkeypatch):
    verb = dataclasses.replace(BY_PATH[("today",)], positionals=(Positional("day", "when", variadic=True),))
    with_verb(monkeypatch, verb)
    assert usage_line(verb) == "papyrus today [<when...>] [--time-zone VALUE] [--runs] [--attention-limit N] [--attention-next-token VALUE]"
    assert parse_command(["today"]).arguments == {}
    assert parse_command(["today", "2026-12-07"]).arguments == {"day": "2026-12-07"}


def test_body_file_and_stdin_fill_the_body(monkeypatch, tmp_path):
    # A group that has moved offers no verb with a body yet, so a moved group's verb stands in for one.
    with_verb(monkeypatch, dataclasses.replace(BY_PATH[("stories", "save-revision")], noun="sites", sub_noun="", verb="save", examples=("papyrus sites save s1",)))
    monkeypatch.setattr(command_runner.StaffReads, "available_commands", command_runner.StaffReads.available_commands | {"sites save"})   # the stand-in verb has its own words
    seen = []
    monkeypatch.setattr(command_runner.StaffReads, "story_save_revision", lambda self, principal, **arguments: seen.append(arguments) or {"saved": True})
    path = tmp_path / "story.md"
    path.write_text("# Story\n\ntext", encoding="utf-8")
    base = ["sites", "save", "s1", "--version-id", "v", "--reason", "why"]
    assert run(*base, "--body-file", str(path), client=Client())[0] == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO("from stdin"))
    assert run(*base, "--body-file", "-", client=Client())[0] == 0
    assert [call["body"] for call in seen] == ["# Story\n\ntext", "from stdin"]
    status, _, err = run(*base, "--body-file", str(tmp_path / "missing.md"), client=Client())
    assert status == 2 and "Could not read the body" in err


def test_former_cli_names_point_to_the_new_words(monkeypatch):
    monkeypatch.setitem(FORMER_BY_WORDS, ("sites", "all"), Former("sites all", ("sites list",)))
    monkeypatch.setitem(FORMER_BY_WORDS, ("old", "thing"), Former("old thing", note="was removed; nothing replaces it."))
    monkeypatch.setattr(grammar_cli, "FORMER_FIRST_WORDS", frozenset({"sites", "old"}))
    assert grammar_cli.claims(["old", "thing"])
    status, _, err = run("sites", "all")
    assert status == 2 and "'sites all' is now 'sites list'." in err and "Usage: papyrus sites list" in err
    status, _, err = run("old", "thing")
    assert "'old thing' was removed; nothing replaces it." in err and "Usage: papyrus help" in err


@pytest.mark.parametrize("route", sorted(GRAMMAR_CLI_ROUTES))
def test_cli_and_mcp_call_the_same_handler_with_the_same_arguments(monkeypatch, tmp_path, route):
    import shlex

    verb = next(item for item in GRAMMAR if item.route == route)
    if verb.lane != "editorial":   # references and knowledge (PPY-617c64, PPY-08bb30): an operator verb is not offered over MCP
        pytest.skip("an operator verb runs on the command line only")
    calls = []
    # a command that runs a row of the operation table is handed (principal, the operation's name, the arguments)  (PPY-50ce3b)
    monkeypatch.setattr(command_runner.StaffReads, verb.command.handler,
                        lambda self, principal, *operation, **arguments: calls.append(operation[1] if operation else arguments) or {"sites": [], "count": 0, **OVERVIEW})
    body_file = tmp_path / "body.txt"
    body_file.write_text("Text", encoding="utf-8")
    run(*shlex.split(verb.examples[0])[1:], "--json", *(["--body-file", str(body_file)] if verb.body else []), client=Client())
    staff = command_runner.StaffReads(Client())
    staff.site_admin = True
    staff.site_names = frozenset({"x"})
    configured_tool(command_runner.Principal("staff", "x", is_agent=True), "papyrus" if verb.access == "read" else "papyrus_write",
                        {"command": verb.examples[0], **({"body": "Text"} if verb.body else {})}, staff=staff)
    assert len(calls) == 2 and calls[0] == calls[1]


def test_no_group_module_defines_legacy_routes():
    """Every group is on the grammar: no group module lists second words for the old dispatch, and the old dispatch has no group left."""
    from papyrus.operator.help_dispatch import route_tree
    from . import cli as content_cli
    from .command_registry import _GROUP_MODULES

    assert not [module.__name__ for module in _GROUP_MODULES if getattr(module, "LEGACY_ROUTES", ())]
    assert route_tree() == {}
    for group in (*CLI_GROUPS, "editorial", "relations", "ontology", "categories"):
        assert not [route for route in content_cli.PORTED_COMMANDS if route.startswith(f"{group}:")], group
    assert not GENERATED_CLI_ROUTES & GRAMMAR_CLI_ROUTES


def _old_route_exists(tree: dict, words: tuple[str, ...]) -> bool:
    node = tree
    for word in words:
        if word not in node:
            return False
        node = node[word]
    return True


def test_every_former_name_is_valid():
    from papyrus.operator.help_dispatch import route_tree

    tree = route_tree()
    for words, former in FORMER_BY_WORDS.items():
        assert len(words) >= 2 or words[0] not in tree, f"{former.old}: a one-word former names a group the old routes no longer have"
        assert not any(path[:len(words)] == words for path in BY_PATH), f"{former.old} is still a verb"
        # A new name in a group that has moved must be a verb; one in a group that has not moved yet (or an old route) names words another slice or the old CLI serves.
        assert all(tuple(new.split()) in BY_PATH or new.split()[0] not in CLI_GROUPS
                   for new in former.new), former.old
        assert former.new or former.note, former.old
        # A former name may sit under a group that is only partly moved (editorial check) when that name is gone from the old routes.
        assert words[0] in CLI_GROUPS or not _old_route_exists(tree, words), former.old


def test_a_site_error_is_reported_with_exit_1(monkeypatch):
    from .operator_errors import GraphQLRequestError

    class Broken:
        def graphql(self, query, variables=None):
            raise GraphQLRequestError("The site API request failed.\nsecond line")

    status, _, err = run("today", client=Broken())
    assert status == 1 and err.startswith("The site API request failed.\nUsage: papyrus today")
    status, out, _ = run("today", "--json", client=Broken())
    assert json.loads(out)["error"]["code"] == "site_error"


def _local_listing(monkeypatch, tmp_path):
    from papyrus.operator.commands import references

    monkeypatch.delenv("PAPYRUS_OPERATOR_FIXTURE_ROOT", raising=False)
    monkeypatch.delenv("PAPYRUS_BACKEND", raising=False)
    monkeypatch.setenv("PAPYRUS_OPERATOR_CONFIG", str(tmp_path / "missing.yaml"))
    listed = []
    monkeypatch.setattr(references, "list_assignments_from_backend", lambda config, **options: listed.append((config.backend, options)))
    return listed


def test_assignments_list_backend_local_lists_the_pod_without_a_site(monkeypatch, tmp_path):
    listed = _local_listing(monkeypatch, tmp_path)
    monkeypatch.setattr(grammar_cli, "_site_for", lambda *a, **k: pytest.fail("the local backend needs no site"))
    assert run("assignments", "list", "--backend", "local", "--limit", "3", "--status", "open")[0] == 0
    assert listed == [("local", {"limit": 3, "status": "open", "assignment_type": ""})]


def test_assignments_list_backend_cloud_runs_the_grammar_verb(monkeypatch, tmp_path):
    listed = _local_listing(monkeypatch, tmp_path)

    class Chosen(Exception):
        pass

    def choose(*args, **kwargs):
        raise Chosen

    monkeypatch.setattr(grammar_cli, "_site_for", choose)
    with pytest.raises(Chosen):
        run("assignments", "list", "--backend", "cloud")
    assert listed == []


def test_assignments_list_an_unknown_backend_is_an_operator_error(monkeypatch, tmp_path):
    _local_listing(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="unknown backend"):
        run("assignments", "list", "--backend", "nowhere")


def test_backend_is_never_a_tool_argument(monkeypatch):
    with pytest.raises(command_runner.InvalidArgument, match="only available on the command line"):
        command_runner.StaffReads(None).assignments_list(command_runner.Principal("staff", "someone", is_operator=True), backend="local")
    with pytest.raises(CommandLineError):
        parse_command(["assignments", "list", "--backend", "local"], runnable=lambda verb: True)


# --- references list on the local pod (legacy-routes slice) ------------------------------------------------------------------------------------------

def _local_reference_listing(monkeypatch, tmp_path):
    from papyrus.operator.commands import references

    monkeypatch.delenv("PAPYRUS_OPERATOR_FIXTURE_ROOT", raising=False)
    monkeypatch.delenv("PAPYRUS_BACKEND", raising=False)
    monkeypatch.setenv("PAPYRUS_OPERATOR_CONFIG", str(tmp_path / "missing.yaml"))
    listed = []
    monkeypatch.setattr(references, "list_references_from_backend", lambda config, **options: listed.append((config.backend, options)))
    return listed


def test_references_list_backend_local_lists_the_pod_without_a_site(monkeypatch, tmp_path):
    listed = _local_reference_listing(monkeypatch, tmp_path)
    monkeypatch.setattr(grammar_cli, "_site_for", lambda *a, **k: pytest.fail("the local backend needs no site"))
    assert run("references", "list", "--backend", "local", "--limit", "3", "--status", "accepted")[0] == 0
    assert listed == [("local", {"limit": 3, "status": "accepted"})]


def test_references_list_takes_the_configured_backend_when_none_is_named(monkeypatch, tmp_path):
    listed = _local_reference_listing(monkeypatch, tmp_path)
    monkeypatch.setenv("PAPYRUS_BACKEND", "local")
    monkeypatch.setattr(grammar_cli, "_site_for", lambda *a, **k: pytest.fail("the local backend needs no site"))
    assert run("references", "list")[0] == 0
    assert listed == [("local", {"limit": 25, "status": ""})]


def test_references_list_backend_cloud_runs_the_grammar_verb(monkeypatch, tmp_path):
    listed = _local_reference_listing(monkeypatch, tmp_path)

    class Chosen(Exception):
        pass

    def choose(*args, **kwargs):
        raise Chosen

    monkeypatch.setattr(grammar_cli, "_site_for", choose)
    with pytest.raises(Chosen):
        run("references", "list", "--backend", "cloud")
    assert listed == []


def test_references_list_an_unknown_backend_is_an_operator_error(monkeypatch, tmp_path):
    _local_reference_listing(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="unknown backend"):
        run("references", "list", "--backend", "nowhere")


def test_references_list_backend_is_never_a_tool_argument():
    with pytest.raises(command_runner.InvalidArgument, match="only available on the command line"):
        command_runner.StaffReads(None).reference_list(command_runner.Principal("staff", "someone", is_operator=True), backend="local")
    with pytest.raises(CommandLineError):
        parse_command(["references", "list", "--backend", "local"], runnable=lambda verb: True)


# --- images, figures, guidelines and system (PPY-9ee137, PPY-7f1d9e) ---------------------------------------------------------------------------------

def test_a_removed_images_ops_or_editorial_name_points_to_its_new_words():
    status, _, err = run("ops", "content", "project", "--all")
    assert status == 2 and "'ops content project' is now 'system pages project'." in err
    status, _, err = run("ops", "mystery")
    assert status == 2 and "'ops' is gone" in err and "papyrus system --help" in err
    status, _, err = run("images", "profile", "get")
    assert status == 2 and "'images profile get' is now 'guidelines show'." in err
    status, _, err = run("images", "retry")
    assert status == 2 and "'images retry' is not built yet" in err
    status, _, err = run("editorial", "languages", "--enable", "es-419")
    assert status == 2 and "'editorial languages' is now 'guidelines list-languages' or 'guidelines set-languages'." in err


def test_every_editorial_word_is_the_grammars_to_answer():
    assert grammar_cli.claims(["editorial", "check", "--draft", "x"]) and grammar_cli.claims(["editorial", "languages"])
    assert grammar_cli.claims(["editorial", "pack"]) and grammar_cli.claims(["editorial", "policies", "list"]) and grammar_cli.claims(["editorial"])
    assert grammar_cli.claims(["ops"]) and grammar_cli.claims(["ops", "corpora", "status"]) and grammar_cli.claims(["system", "config", "show"])


def test_a_system_read_on_the_command_line_needs_the_admin_group_or_operator_credentials(monkeypatch):
    monkeypatch.setattr(command_runner.StaffReads, "_sources", lambda self: type("Sources", (), {"environment": {}})())
    monkeypatch.setattr("papyrus_content.publish_gate.publish_approval", lambda client: "required")
    monkeypatch.setattr("papyrus_content.editorial_checks.settings_from", lambda store: {"enabled": True, "languages": {"primary": "en"}})
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: False)
    status, _, err = run("system", "config", "show", client=Client())
    assert status == 1 and "site's admin group" in err
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: True)
    status, out, _ = run("system", "config", "show", "--json", client=Client())
    assert status == 0 and json.loads(out)["result"]["publishApproval"] == "required"
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: False)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert run("system", "config", "show", client=Client())[0] == 0


def test_a_local_projection_needs_no_auth_iam_but_a_bucket_does(monkeypatch):
    from . import system_cli

    ran = []
    monkeypatch.setattr(system_cli, "pages_project", lambda argv: ran.append(argv) or 0)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    assert run("system", "pages", "project", "--all", "--from-dir", "content", "--out", "out", client=Client())[0] == 0
    assert run("system", "pages", "project", "--all", "--from-dir=content", "--out", "out", client=Client())[0] == 0
    assert ran == [["--all", "--from-dir", "content", "--out", "out"], ["--all", "--from-dir=content", "--out", "out"]]
    status, _, err = run("system", "pages", "project", "--all", "--from-dir", "content", "--out", "out", "--bucket", "b", client=Client())
    assert status == 1 and "papyrus --auth iam system pages project" in err and len(ran) == 2


def test_an_operator_system_command_needs_auth_iam_and_passes_its_words_through(monkeypatch):
    from . import system_cli

    ran = []
    monkeypatch.setattr(system_cli, "pages_project", lambda argv: ran.append(argv) or 0)
    status, _, err = run("system", "pages", "project", "--all", client=Client())
    assert status == 1 and "papyrus system pages project is an operator command" in err and "papyrus --auth iam system pages project" in err and ran == []
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert run("system", "pages", "project", "--all", "--bucket", "b", "--json", client=Client())[0] == 0   # --json is that command's own flag
    assert ran == [["--all", "--bucket", "b", "--json"]]
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH")
    ran.clear()
    status, out, _ = run("system", "pages", "project", "--help")
    assert status == 0 and ran == [] and out.startswith("Usage: papyrus system pages project")   # help needs no credentials and no site, and never runs the command
    exported = []
    monkeypatch.setattr(system_cli, "content_export_published", lambda argv: exported.append(argv) or 0)
    assert run("system", "content", "export-published", "--auth", "guest", "--out", "x")[0] == 0 and exported == [["--auth", "guest", "--out", "x"]]   # it names its own lane


def test_a_check_that_finds_problems_exits_1(monkeypatch):
    monkeypatch.setattr(command_runner.StaffReads, "figure_check", lambda self, principal, **arguments: {"ok": False, "problems": ["figure.svg uses {nope}"], "warnings": []})
    monkeypatch.setattr(sys, "stdin", io.StringIO("<svg/>"))
    status, out, _ = run("figures", "check", "--metadata", '{"slug": "x"}', "--body-file", "-", client=Client())
    assert status == 1 and "figure.svg uses {nope}" in out


# --- the remaining editorial groups (PPY-e509d3) -----------------------------------------------------------------------------------------------------

REMAINING_GROUPS = ("ideas", "editions", "videos", "readers")


@pytest.mark.parametrize("group", REMAINING_GROUPS)
@pytest.mark.parametrize("form", [[], ["--help"]])
def test_a_remaining_editorial_group_lists_every_verb(group, form):
    status, out, _ = run(group, *form)
    assert status == 0
    for verb in GRAMMAR:
        if verb.noun == group:
            assert f"  {verb.verb}" in out, (group, verb.verb)


def test_stories_backfill_reference_links_is_refused_without_aws_credentials(monkeypatch):
    status, _, err = run("stories", "backfill-reference-links", "--site", "x", "--dry-run", client=Client())
    assert status == 1 and "papyrus stories backfill-reference-links is an operator command. Run it with AWS credentials: papyrus --auth iam stories backfill-reference-links" in err


def test_a_wrapped_verb_of_the_remaining_groups_passes_json_dry_run_and_site_through_unchanged(monkeypatch):
    seen = []
    from .ideas import commands as ideas_commands   # the submodule is not imported by the package; run alone, `ideas.commands` was missing

    monkeypatch.setattr(ideas_commands, "monitor_stories_command", lambda argv: seen.append(argv))
    assert run("ideas", "generate-from-monitors", "--site", "shipped", "--dry-run", "--json", client=Client())[0] == 0
    assert seen == [["--site", "shipped", "--dry-run", "--json"]]   # --site names a publication here; it is not the CLI's site choice


@pytest.mark.parametrize("verb", [verb for verb in GRAMMAR if verb.cli_function and verb.noun in (*REMAINING_GROUPS, "stories")], ids=lambda verb: verb.words)
def test_help_on_a_wrapped_verb_of_the_remaining_groups_prints_its_usage_and_never_calls_the_function(monkeypatch, verb):
    import importlib

    module, _, name = verb.cli_function.partition(":")
    target = importlib.import_module(f"papyrus_content.{module}")
    called = []
    monkeypatch.setattr(target, name, lambda *a, **k: called.append(a))
    status, out, _ = run(*verb.path, "--help")
    assert status == 0 and out.startswith(f"Usage: papyrus {verb.words}") and called == []


def test_the_stories_group_serves_no_old_route():
    from papyrus.operator.help_dispatch import route_tree
    from . import cli as content_cli
    from .grammar import stories

    assert not getattr(stories, "LEGACY_ROUTES", ())
    assert "stories" not in route_tree()
    assert not {route for route in content_cli.PORTED_COMMANDS if route.startswith("stories:")}
