"""A verb that moved from a wrapped function keeps its command line: help and argument errors need no site, and JSON and written files are the function's own."""
import io
import json

import pytest

from .. import grammar_cli, graphql_authoring, proposals_commands, reader_commands
from ..command_registry import BY_PATH, PARITY
from ..command_runner import ToolForbidden
from ..operator_errors import GraphQLRequestError
from .roles import ADMIN, ParityDeclaration, UnsettledSite, enforce_role_gate

MOVED_WORDS = sorted(PARITY.declarations)
WORDS_WITH_A_REQUIRED_FILE = sorted(words for words in MOVED_WORDS if BY_PATH[tuple(words.split())].required_files)
NO_SITE = "No site is selected. Sign in to a deployed site with `papyrus login <site>`."


@pytest.fixture(autouse=True)
def machine_with_no_site(monkeypatch):
    def no_site(*args, **kwargs):
        raise ValueError(NO_SITE)

    monkeypatch.setattr(graphql_authoring, "create_authoring_client", no_site)
    monkeypatch.setattr("papyrus_content.site_selection.choose", lambda: None)
    for name in ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_SITE", "PAPYRUS_GRAPHQL_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)


def run(*words, **options):
    out, err = io.StringIO(), io.StringIO()
    code = grammar_cli.run(list(words), out=out, err=err, **options)
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("words", MOVED_WORDS)
def test_help_opens_with_the_usage_line(words):
    code, printed, _ = run(*words.split(), "--help")
    assert code == 0 and printed.startswith(f"Usage: papyrus {words}")


@pytest.mark.parametrize("words", MOVED_WORDS)
def test_an_unknown_flag_answers_with_the_usage_line(words):
    code, _, error = run(*words.split(), "--no-such-flag")
    assert code == 2 and "Unknown flag '--no-such-flag'" in error and f"Usage: papyrus {words}" in error


@pytest.mark.parametrize("words", WORDS_WITH_A_REQUIRED_FILE)
def test_a_required_file_is_shown_as_required_and_its_absence_is_an_argument_error(words):
    verb = BY_PATH[tuple(words.split())]
    given = [part for name in verb.required for part in (f"--{verb.flag_name(name)}", _a_value_for(verb, name))]
    code, _, error = run(*words.split(), *given)
    assert code == 2 and f"Missing --{verb.cli_flags[verb.required_files[0]]}." in error
    assert all(f" --{verb.cli_flags[name]} VALUE" in error for name in verb.required_files)


def _a_value_for(verb, name):
    rule = verb.command.schema_for(False)["properties"][name]
    return rule["enum"][0] if "enum" in rule else "1"


def test_an_argument_error_the_function_finds_comes_before_the_missing_site():
    with pytest.raises(ValueError, match="requires --body"):
        run("readers", "file-proposal", "--kind", "merge", "--title", "T")


def test_a_right_line_with_no_site_says_how_to_sign_in(monkeypatch):
    monkeypatch.setattr(proposals_commands, "create_authoring_client", graphql_authoring.create_authoring_client)
    code, _, error = run("readers", "list-proposals")
    assert code == 2 and "papyrus login" in error


def test_a_site_known_to_give_an_editor_still_refuses_an_admin_verb():
    class Staff:
        client = object()

    class Editor:
        is_operator = False

    with pytest.raises(ToolForbidden, match="admin group"):
        enforce_role_gate(Editor(), Staff(), ParityDeclaration(least_role=ADMIN), {}, words="x y", writes=False)
    Staff.client = UnsettledSite(ValueError(NO_SITE))
    enforce_role_gate(Editor(), Staff(), ParityDeclaration(least_role=ADMIN), {}, words="x y", writes=False)
    with pytest.raises(ValueError, match="No site is selected"):
        Staff.client.graphql("query { x }")


def test_the_session_reads_that_need_no_site_run_ahead_of_the_checkout_root_guard(monkeypatch):
    from . import adapter

    monkeypatch.setattr(adapter, "_function_of", lambda plan: lambda argv: print(plan.words))

    def refuse_every_checkout(args):
        raise AssertionError("root guard")

    for words in ("whoami", "links"):
        code, printed, _ = run(words, enforce_root_guard=refuse_every_checkout)
        assert code == 0 and printed == f"{words}\n"


class SiteWithNoProposals:
    endpoint, tenant_id = "https://site.example.test/graphql", None

    def graphql(self, query, variables=None):
        return {"listProposals": {"items": [], "nextToken": None}}


def test_json_is_what_the_function_prints_with_no_envelope():
    code, printed, _ = run("readers", "list-proposals", "--json", client=SiteWithNoProposals())
    assert code == 0 and json.loads(printed)["proposals"] == []


def test_a_refusal_of_a_line_that_asks_for_json_still_names_the_usage_on_standard_error():
    code, printed, error = run("readers", "pin-proposal", "--json")
    assert code == 2 and not printed and "Missing <proposal-id>." in error and "Usage: papyrus readers pin-proposal" in error


def test_a_rejected_sign_in_reaches_the_entry_point_that_explains_how_to_renew_it():
    class SiteWithAnExpiredSignIn(SiteWithNoProposals):
        def graphql(self, query, variables=None):
            raise GraphQLRequestError("GraphQL request failed: 401 Unauthorized")

    with pytest.raises(GraphQLRequestError, match="401"):
        run("readers", "list-proposals", client=SiteWithAnExpiredSignIn())


def test_the_function_writes_the_file_the_person_named(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(reader_commands, "reader_feedback_export", lambda flags: seen.append(flags))
    target = str(tmp_path / "feedback.json")
    code, _, _ = run("readers", "export-feedback", "--out", target)
    assert code == 0 and seen[0][seen[0].index("--out") + 1] == target
    seen.clear()
    assert run("readers", "export-feedback")[0] == 0 and "--out" not in seen[0]


def test_what_the_function_printed_before_it_failed_is_still_printed(monkeypatch, capsys):
    def fails_after_one_line(flags):
        print("created\t1/2")
        raise ValueError("1 of 2 sources were not confirmed")

    monkeypatch.setattr(reader_commands, "reader_feedback_export", fails_after_one_line)
    with pytest.raises(ValueError, match="not confirmed"):
        run("readers", "export-feedback")
    assert "created\t1/2" in capsys.readouterr().out
