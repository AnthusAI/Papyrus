import json

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import Principal, StaffReads, run_command
from ..job_kinds.fakes import ADMIN_PERSON, ADMINS, EDITOR_PERSON, EXAMPLE_KINDS, FREE, PERSONS, READER
from .J00_job_cancel import CANCEL_WORDS, NEEDS_A_SIGN_IN
from .fixtures_for_tests._skip_and_catch_up_site import SkipAndCatchUpSite
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

PERSON = Principal("staff", "edie@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="edie@example.test")
FREE_RUN = "job-free-example-000001"
ADMIN_RUN = "job-admin-example-000001"
REASON = "Sent to the wrong agent"


@pytest.fixture(autouse=True)
def signed_in_with_no_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_GRAPHQL_AUTH", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PAPYRUS_DOOR_SITE_ID", "example-site")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "alpha")


def site_of(group):
    site = SkipAndCatchUpSite(group)
    site.jobs.kinds = dict(EXAMPLE_KINDS)
    return site


def cancel(site, principal=PERSON, run=FREE_RUN, *, through=None, **arguments):
    staff = StaffReads(site)
    staff.site_admin = "admin" in site.groups
    staff.available_commands = frozenset({CANCEL_WORDS})
    if through:
        staff.through = through
    with site.connected():
        return run_command(principal, CANCEL_WORDS, {"run": run, "reason": REASON, **arguments}, staff=staff)


def start(site, kind="free-example", identity=EDITOR_PERSON):
    assert site.jobs.start(kind, {"word": "one"}, identity)["ok"]


def test_the_verb_is_for_editors_on_both_surfaces_and_takes_the_instruction_flags():
    command = BY_ROUTE[BY_PATH[tuple(CANCEL_WORDS.split())].route]
    assert set(command.required) == {"run", "reason"} and {"onInstructionOf", "quote"} <= set(command.optional)
    assert PARITY.declarations[CANCEL_WORDS].least_role == "editor"


@pytest.mark.parametrize("through", ["cli", None])
@pytest.mark.parametrize("group", ["editor", "admin"])
def test_a_job_that_has_not_started_is_canceled_at_once(group, through):
    site = site_of(group)
    start(site)
    answer = cancel(site, through=through)
    assert answer["exitCode"] == 0 and "canceled" in answer["text"] and "cancelRequested" not in answer["text"]
    run = site.jobs.world.runs[FREE_RUN]
    assert (run["runStatus"], run["outcomeReason"]) == ("completed", "canceled") and "person: edie@example.test" in run["resultSummary"]


def test_a_job_under_way_is_asked_to_stop():
    site = site_of("editor")
    start(site)
    site.jobs.world.runs[FREE_RUN]["runStatus"] = "running"
    answer = cancel(site)
    assert answer["exitCode"] == 0 and "cancelRequested" in answer["text"] and "running" in answer["text"]
    assert site.jobs.world.runs[FREE_RUN]["outcomeReason"] == "cancel_requested"


def test_an_editor_may_cancel_an_editors_job_that_an_admin_started():
    site = site_of("editor")
    start(site, identity=ADMIN_PERSON)
    assert cancel(site)["exitCode"] == 0


def test_an_editor_is_refused_an_admin_only_kind_and_nothing_changes():
    site = site_of("editor")
    start(site, "admin-example", ADMIN_PERSON)
    answer = cancel(site, run=ADMIN_RUN)
    assert answer["exitCode"] == 2
    assert site.jobs.world.runs[ADMIN_RUN]["runStatus"] == "queued"


def test_an_admin_may_cancel_any_kind():
    site = site_of("admin")
    start(site, "admin-example", ADMIN_PERSON)
    assert cancel(site, run=ADMIN_RUN)["exitCode"] == 0
    assert site.jobs.world.runs[ADMIN_RUN]["outcomeReason"] == "canceled"


def test_a_reader_is_refused():
    site = site_of("reader")
    start(site)
    answer = cancel(site)
    assert answer["exitCode"] == 2
    assert site.jobs.world.runs[FREE_RUN]["runStatus"] == "queued"


def test_an_agent_needs_the_quote_for_an_admin_kind_and_not_for_an_editor_kind():
    site = site_of("admin")
    start(site, "admin-example", ADMIN_PERSON)
    start(site)
    assert cancel(site, AGENT, FREE_RUN)["exitCode"] == 0
    refused = cancel(site, AGENT, ADMIN_RUN)
    assert refused["exitCode"] == 2 and site.jobs.world.runs[ADMIN_RUN]["runStatus"] == "queued"
    allowed = cancel(site, AGENT, ADMIN_RUN, onInstructionOf="edie@example.test", quote="Cancel the rebuild")
    assert allowed["exitCode"] == 0 and "agent: agent-1" in site.jobs.world.runs[ADMIN_RUN]["resultSummary"]


@pytest.mark.parametrize("run", ["procedure-run-1", "job-nothing-000001", "job-free-example-000009"])
def test_a_run_that_is_not_a_job_or_is_not_there_is_refused_in_plain_words(run):
    site = site_of("editor")
    start(site)
    answer = cancel(site, run=run)
    assert answer["exitCode"] == 2
    assert [row["runStatus"] for row in site.jobs.world.runs.values()] == ["queued"]


def test_a_finished_job_is_refused_and_left_as_it_was():
    site = site_of("editor")
    start(site)
    assert cancel(site)["exitCode"] == 0
    before = dict(site.jobs.world.runs[FREE_RUN])
    again = cancel(site)
    assert again["exitCode"] == 2 and site.jobs.world.runs[FREE_RUN] == before


def test_aws_credentials_cannot_cancel_a_job(monkeypatch):
    site = site_of("editor")
    start(site)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    answer = cancel(site, through="cli")
    assert answer["exitCode"] == 2 and site.jobs.world.runs[FREE_RUN]["runStatus"] == "queued"
    assert "papyrus login" in NEEDS_A_SIGN_IN


def test_the_hosted_tool_schema_names_the_run_the_reason_and_the_instruction_flags():
    from ..hosted_commands import hosted_commands

    assert CANCEL_WORDS in hosted_commands({}, tenant=None, single_publication=True)
    command = BY_ROUTE[BY_PATH[tuple(CANCEL_WORDS.split())].route]
    assert command.required == {"run": {"type": "string"}, "reason": {"type": "string"}}
    assert command.optional["onInstructionOf"] == {"type": "string", "minLength": 1} and command.writes == "writes"


def test_the_printed_words_name_the_transition_and_the_run():
    site = site_of("editor")
    start(site)
    assert cancel(site)["text"].startswith(f"{FREE_RUN}\tcanceled\t")
    start(site)
    second = "job-free-example-000002"
    site.jobs.world.runs[second]["runStatus"] = "started"
    assert cancel(site, run=second)["text"].startswith(f"{second}\tcancelRequested\t")


def test_the_command_line_signed_out_exits_2_and_says_to_log_in(monkeypatch):
    import io

    from .. import grammar_cli, graphql_authoring

    def no_site(*args, **kwargs):
        raise ValueError("No site is selected. Sign in to a deployed site with `papyrus login <site>`.")

    monkeypatch.setattr(graphql_authoring, "create_authoring_client", no_site)
    monkeypatch.setattr("papyrus_content.site_selection.choose", lambda: None)
    for name in ("PAPYRUS_SITE", "PAPYRUS_GRAPHQL_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)
    error = io.StringIO()
    code = grammar_cli.run(["procedures", "runs", "cancel", FREE_RUN, "--reason", REASON], out=io.StringIO(), err=error)
    assert code == 2 and "papyrus login" in error.getvalue()
