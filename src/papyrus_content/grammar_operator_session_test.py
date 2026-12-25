"""The operator and session groups on the grammar: login, logout, whoami, doctor, links, pods, system analysis, cyclotron, account and site, and the design system under figures."""
from features_backend.fixtures.tool_session import call_tool as configured_tool
import io
import json
import re
from pathlib import Path

import pytest

from . import grammar_cli, command_runner
from .command_grammar import parse_command
from .command_registry import BY_PATH, CLI_ANY, GRAMMAR, OPERATOR_WRITE, PARITY, REGISTRY

SESSION = ("login", "logout", "whoami", "doctor", "links")
SESSION_VERBS_MOVED_ONTO_BOTH_SURFACES = tuple(name for name in SESSION if name in PARITY.declarations)   # run through the parity adapter; parity/A15_test.py covers them
SESSION_VERBS_STILL_WRAPPING_A_COMMAND_LINE_FUNCTION = tuple(name for name in SESSION if name not in PARITY.declarations)


def _belongs_to_this_slice(noun: str, words: str) -> bool:
    groups = {*SESSION_VERBS_STILL_WRAPPING_A_COMMAND_LINE_FUNCTION, "pods"}
    return noun in groups or words.startswith(("system analysis", "system cyclotron", "system account", "system site", "figures download", "figures publish"))


def _wrapped() -> list:
    """Every verb of this slice that wraps a command-line function."""
    return [verb for verb in GRAMMAR if verb.cli_function and _belongs_to_this_slice(verb.noun, verb.words)]


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    monkeypatch.setenv("PAPYRUS_SITE", "")
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_ENDPOINT", raising=False)


def run(*args, **options):
    out, err = io.StringIO(), io.StringIO()
    status = grammar_cli.run(list(args), out=out, err=err, **options)
    return status, out.getvalue(), err.getvalue()


def test_a_removed_word_is_refused_like_any_unknown_word():
    for line in (("design-system", "push", "./ds"), ("pod", "check", "./notes"), ("analysis", "run-now", "--profile", "x"), ("account", "up"), ("auth", "status")):
        status, _, err = run(*line)
        assert status != 0 and "is now" not in err and "was removed" not in err and "moved to" not in err, (line, err)


def test_the_session_verbs_are_top_level_words_that_run_ahead_of_the_site_checks():
    for name in SESSION_VERBS_STILL_WRAPPING_A_COMMAND_LINE_FUNCTION:
        verb = BY_PATH[(name,)]
        assert verb.lane == CLI_ANY and verb.before_site_checks and verb.cli_function and len(verb.summary) <= 72
        assert verb.noun == name and verb.verb == ""


def test_the_wrapped_verbs_answer_help_with_lane_and_writes_and_never_run(monkeypatch):
    def boom(verb, argv):
        raise AssertionError(f"{verb.words} ran its function for --help")

    monkeypatch.setattr(grammar_cli, "_call_function", boom)
    verbs = _wrapped()
    words_moved_out_of_this_slice = [words for words in PARITY.declarations if _belongs_to_this_slice(words.split()[0], words) and words not in SESSION_VERBS_MOVED_ONTO_BOTH_SURFACES]
    assert len(verbs) >= 32 - len(SESSION_VERBS_MOVED_ONTO_BOTH_SURFACES) - len(words_moved_out_of_this_slice)
    for verb in verbs:
        status, out, err = run(*verb.path, "--help", enforce_root_guard=lambda args: (_ for _ in ()).throw(AssertionError("root guard")))
        assert status == 0 and "Lane:" in out and ("Writes:" in out or "Reads only" in out or "Changes the site" in out) and out.startswith("Usage: papyrus "), (verb.words, out, err)


@pytest.mark.parametrize("name", SESSION_VERBS_STILL_WRAPPING_A_COMMAND_LINE_FUNCTION)
def test_a_session_verb_runs_before_the_root_guard_and_the_site_check(monkeypatch, name):
    seen = []
    monkeypatch.setattr(grammar_cli, "_call_function", lambda verb, argv: seen.append((verb.words, argv)) or 0)
    monkeypatch.setenv("PAPYRUS_SITE", "unknown.example")
    guard = lambda args: (_ for _ in ()).throw(AssertionError("the root guard ran"))
    words = {"doctor": ["--offline"], "links": ["--story", "story-1"]}.get(name, ["shipped.anth.us"])
    assert run(name, *words, enforce_root_guard=guard)[0] == 0
    assert seen == [(name, words)]
    # a verb that is not a session verb still meets the guard
    with pytest.raises(AssertionError, match="root guard"):
        run("pods", "load", "folder", enforce_root_guard=guard)


def test_whoami_with_no_renew_never_renews_the_session(monkeypatch, capsys):
    from . import cli_user_auth

    class Config:
        publication = "https://one.example"
        graphql_endpoint = "https://one.example/graphql"

    class Session:
        def headers(self, endpoint):
            raise AssertionError("whoami --no-renew renewed the session")

        def status(self):
            return {"publication": "https://one.example", "signed_in": True}

    monkeypatch.setattr(cli_user_auth, "_existing_targets", lambda args, all_by_default: [Config()])
    monkeypatch.setattr(cli_user_auth, "session_for", lambda config: Session())
    assert cli_user_auth.whoami_command(["--no-renew"]) == 0
    assert json.loads(capsys.readouterr().out)["signed_in"] is True
    with pytest.raises(AssertionError, match="renewed"):
        cli_user_auth.whoami_command([])


def test_check_google_secrets_keeps_its_own_site_flag(monkeypatch):
    parsed = parse_command(["system", "site", "check-google-secrets", "--site", "infra/site.json", "--branch", "main"], cli=True)
    assert parsed.verb.words == "system site check-google-secrets" and parsed.site is None
    assert parsed.arguments == {"argv": ["--site", "infra/site.json", "--branch", "main"]}
    other = parse_command(["system", "site", "set-google-secrets", "--site=../x/infra/site.json"], cli=True)
    assert other.arguments == {"argv": ["--site=../x/infra/site.json"]}
    seen = []
    monkeypatch.setattr(grammar_cli, "_call_function", lambda verb, argv: seen.append(argv) or 0)
    assert run("system", "site", "check-google-secrets", "--site", "infra/site.json")[0] == 0
    assert seen == [["--site", "infra/site.json"]]


def test_a_site_writing_analysis_verb_needs_the_operator_lane_and_reading_does_not(monkeypatch):
    seen = []
    monkeypatch.setattr(grammar_cli, "_call_function", lambda verb, argv: seen.append(verb.words) or 0)
    status, _, err = run("system", "analysis", "run-profile", "--profile", "reference-entity-graph")
    assert status == 1 and "operator command" in err and "papyrus --auth iam system analysis run-profile" in err and seen == []
    lines = {"create-reindex-assignment": ["--profile", "p"], "run-assignment": ["--assignment", "a"], "publish-graph-snapshot": ["--corpus-key", "c", "--snapshot", "e:s"],
             "import-graph-artifact": ["--import-run", "r"]}
    for word, flags in lines.items():
        assert run("system", "analysis", word, *flags)[0] == 1
    assert run("system", "analysis", "list-profiles")[0] == 0 and run("system", "analysis", "preview-reindex", "--profile", "p")[0] == 0
    assert seen == ["system analysis list-profiles", "system analysis preview-reindex"]
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert run("system", "analysis", "run-profile", "--profile", "p")[0] == 0 and seen[-1] == "system analysis run-profile"
    writes = {verb.words for verb in GRAMMAR if verb.words.startswith("system analysis") and verb.lane == OPERATOR_WRITE}
    assert writes == {f"system analysis {word}" for word in ("create-reindex-assignment", "run-profile", "run-assignment", "publish-graph-snapshot", "import-graph-artifact")}


DESIGN = {"publication": "pub", "version": 2, "itemId": "item-2", "contentHash": "abc", "savedBy": "Ada", "savedAt": "2026-12-01T00:00:00Z", "reason": "New font",
          "figureRoles": ["accent"], "typeRoles": ["body"], "canvas": {}, "files": ["mapping.json"], "fonts": {"fonts/D.ttf": {"byteSize": 10}}, "examples": ["one"],
          "settings": {"requireDarkFigures": True}}


def test_the_hosted_papyrus_tool_serves_figures_show_design_system(monkeypatch):
    from .figures import design_system_cli, records

    verb = BY_PATH[("figures", "design", "show")]
    assert verb.words not in __import__("papyrus_content.staff_visuals", fromlist=["x"]).HOSTED_UNAVAILABLE_COMMANDS
    stored = type("Stored", (), {})()
    monkeypatch.setattr(records, "open_records", lambda client=None: object())
    monkeypatch.setattr(design_system_cli, "read_stored", lambda opened, version: stored if version != 9 else None)
    monkeypatch.setattr(design_system_cli, "describe_stored", lambda item, guide=False: DESIGN)
    staff = command_runner.StaffReads(client=object())
    result = command_runner.run_command(command_runner.Principal("staff", "ada", is_operator=False), "figures design show", {}, staff=staff)
    assert result["designSystem"] == DESIGN and "next" not in result   # what to do next is hints, which follow the caller's surface
    none = command_runner.run_command(command_runner.Principal("staff", "ada", is_operator=False), "figures design show", {"version": 9}, staff=staff)
    assert none["designSystem"] is None


def test_the_hosted_papyrus_tool_and_the_command_line_both_serve_the_design_system(monkeypatch):
    from .figures import design_system_cli, records

    stored = object()
    monkeypatch.setattr(records, "open_records", lambda client=None: object())
    monkeypatch.setattr(design_system_cli, "read_stored", lambda opened, version: stored)
    monkeypatch.setattr(design_system_cli, "describe_stored", lambda item, guide=False: DESIGN)
    staff = command_runner.StaffReads(object())
    tool = configured_tool(command_runner.Principal("staff", "x", is_agent=True), "papyrus", {"command": "figures design show"}, staff=staff)
    assert tool["ok"] is True and tool["result"]["designSystem"] == DESIGN
    status, out, _ = run("figures", "design", "show", client=object())
    assert status == 0 and [line for line in out.splitlines() if not line.startswith("hint\t")] == design_system_cli.show_lines(DESIGN)
    status, out, _ = run("figures", "design", "show", "--json", client=object())
    assert json.loads(out)["result"] == tool["result"]   # the same answer; the hints differ by surface (a command-line step is words for a person over MCP)


def test_show_design_system_prints_the_lines_it_always_printed():
    from .figures.design_system_cli import NONE_SAYS, show_lines

    lines = show_lines(DESIGN)
    assert lines[0] == "figures\tdesign-show\tpub\tversion 2\titem-2"
    assert "figures\tdesign-show\tfonts\tfonts/D.ttf (10 bytes)" in lines and "figures\tdesign-show\tsettings\trequireDarkFigures = true" in lines
    assert not [line for line in lines if line.startswith("figures\tdesign-show\tnext\t")]   # the hint lines say what to do next
    assert show_lines(None) == [NONE_SAYS] and "papyrus figures publish-design-system DIR --reason TEXT" in NONE_SAYS


def test_the_pods_and_account_words_are_the_new_ones():
    from papyrus.pod import cli as pod_cli
    from papyrus.account import cli as account_cli

    assert [verb.verb for verb in GRAMMAR if verb.noun == "pods"] == ["create", "generate-ids", "check", "build", "load"]
    assert {name: pod_cli.USAGE[name].split()[2] for name in pod_cli.USAGE} == {"init": "create", "id": "generate-ids", "check": "check", "build": "build", "load": "load"}
    assert {verb.verb for verb in GRAMMAR if verb.words.startswith("system account")} == {"plan", "apply", "write-stacks-file"}
    assert all(text.startswith("papyrus system account ") for text in account_cli.USAGE.values())
    assert "account" not in __import__("papyrus.operator.help_dispatch", fromlist=["x"]).route_tree()


def test_a_wrapped_verb_that_fails_for_missing_arguments_prints_its_usage_with_the_error(capsys):
    from papyrus.operator.help_dispatch import print_usage_for_error

    print_usage_for_error(["pods", "check"], ValueError("papyrus pods check requires POD, the folder of notes."))
    assert "Usage: papyrus pods check <pod>" in capsys.readouterr().err


def test_every_wrapped_function_is_importable():
    import importlib

    for verb in _wrapped():
        module, _, name = verb.cli_function.partition(":")
        target = module if module.startswith(("papyrus_content.", "papyrus.")) else f"papyrus_content.{module}"
        assert callable(getattr(importlib.import_module(target), name)), verb.words


def test_no_product_text_names_a_route_this_slice_removed():
    root = Path(__file__).resolve().parents[2]
    words = ("pod (?:init|id|check|build|load)", "account (?:plan|up|render)", "site google-secrets", "design-system (?:show|pull|push)", "auth status",
             "cyclotron (?:export-priming|export-examples|evaluate-promotion)", "analysis (?:profiles|validate-profiles|reindex-plan|preview-reindex|create-reindex-assignment|run-now|"
             "execute-assignment|entity-graph-preflight|graph-artifacts|publish-graph-snapshot|import-graph-artifact|doctor-entity-graph|test)")
    pattern = re.compile(r"papyrus(?: --(?:auth|site|backend)(?:=\S+| \S+))* (" + "|".join(words) + r")(?![\w-])")
    allowed = {"src/papyrus/pod/context.py",   # the generated context a pod carries says "by papyrus pod init"; a pod's copy must match it byte for byte, so the sentence cannot change
               "docs/plans/dataparade-newsroom-account-move.md",   # a dated runbook against a pinned older release
               "docs/releasing.md"}   # its release note for this slice names the removed words on purpose
    folders = ("src", "lib", "components", "amplify", "docs", "skills", ".agents/skills", "scripts", "infra")
    found = []
    for folder in folders:
        for path in (root / folder).rglob("*"):
            relative = path.relative_to(root).as_posix()
            if (not path.is_file() or path.suffix not in (".py", ".ts", ".tsx", ".md", ".sh", ".cjs", ".feature", ".yml", ".yaml") or relative in allowed or "__pycache__" in relative
                    or "node_modules" in relative or "/grammar/" in relative or relative.endswith(("_test.py", ".test.ts", ".test.tsx")) or relative.startswith("infra/cdk.out")):
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if pattern.search(line):
                    found.append(f"{relative}:{number}: {line.strip()[:120]}")
    for name in ("package.json", "README.md", "AGENTS.md"):
        for number, line in enumerate((root / name).read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                found.append(f"{name}:{number}: {line.strip()[:120]}")
    assert not found, "\n".join(found[:20])
