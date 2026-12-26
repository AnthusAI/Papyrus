import json
from contextlib import nullcontext

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..operator_errors import GraphQLRequestError, GraphQLTimeoutError
from . import B03
from .audit import audit_captured
from .roles import ADMIN, EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
VERB_WORDS = [B03.RERENDER_WORDS, B03.UPDATE_LIVE_WORDS, B03.INSPECT_WORDS]
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "rebuild the pages"}
JOB = {"scheduled": True, "jobKey": "rerender#story#story-1#purge#", "job": {"jobId": "job-1", "state": "queued"}}


class SiteWithOnlyTheRefreshMutation:
    """A fake site that answers ``refreshSitePages`` and refuses everything else, as the group rules let an editor call it."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def graphql(self, query, variables=None):
        assert "refreshSitePages(" in query, query
        self.requests.append(json.loads(variables["input"]))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return {"refreshSitePages": json.dumps({"operation": self.requests[-1]["operation"], **answer})}


@pytest.fixture(autouse=True)
def poisoned_aws(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)


def run(words, principal, site, *, through=None, admin=False, **arguments):
    staff = StaffReads(site)
    staff.site_admin = admin
    staff.available_commands = frozenset(VERB_WORDS)
    if through:
        staff.through = through
    return run_command(principal, words, arguments, staff=staff)


def test_the_three_verbs_are_registered_with_their_least_role_and_inspect_only_reads():
    assert {words: B03.MOVED[words].least_role for words in VERB_WORDS} == {B03.RERENDER_WORDS: ADMIN, B03.UPDATE_LIVE_WORDS: EDITOR, B03.INSPECT_WORDS: EDITOR}
    commands = {words: BY_ROUTE[BY_PATH[tuple(words.split())].route] for words in VERB_WORDS}
    assert {words: command.writes for words, command in commands.items()} == {B03.RERENDER_WORDS: "writes", B03.UPDATE_LIVE_WORDS: "writes", B03.INSPECT_WORDS: "reads"}
    assert set(commands[B03.INSPECT_WORDS].optional) == {"story", "path", "paths", "json"}


@pytest.mark.parametrize("words,arguments,answer,sent", [
    (B03.UPDATE_LIVE_WORDS, {"story": "story-1", "run": True}, {"ok": True, "invalidation": {"ok": True, "status": "invalidated"}, "verdict": "LIVE"},
     {"operation": "site_update_live", "storyLineageId": "story-1", "dryRun": False, "confirm": True, "verifySeconds": 10}),
    (B03.INSPECT_WORDS, {"path": ["/articles/a/"]}, {"ok": True, "verdict": "EVERYTHING CURRENT"}, {"operation": "site_inspect", "path": "/articles/a/"}),
    (B03.RERENDER_WORDS, {"story": "story-1", "dryRun": True}, {"ok": True, "dryRun": True, "rendered": {"ok": True, "dryRun": True, "count": 1, "wouldWrite": ["a.html"]}},
     {"operation": "site_rerender_pages", "scope": "story", "storyLineageId": "story-1", "invalidate": True, "dryRun": True, "confirm": False}),
])
def test_both_surfaces_send_one_request_and_answer_the_same(words, arguments, answer, sent):
    answers = []
    for through in ("cli", None):
        site = SiteWithOnlyTheRefreshMutation(answer)
        answers.append(run(words, ADMIN_PERSON, site, through=through, admin=True, **arguments))
        assert site.requests == [sent]
    assert answers[0] == answers[1] and answers[0]["exitCode"] == 0


def test_an_editor_runs_update_live_and_inspect_but_not_rerender():
    ok = {"ok": True, "verdict": "EVERYTHING CURRENT"}
    assert run(B03.UPDATE_LIVE_WORDS, EDITOR_PERSON, SiteWithOnlyTheRefreshMutation(ok), story="story-1")["exitCode"] == 0
    assert run(B03.INSPECT_WORDS, EDITOR_PERSON, SiteWithOnlyTheRefreshMutation(ok), story="story-1")["text"].startswith("EVERYTHING CURRENT")
    site = SiteWithOnlyTheRefreshMutation(ok)
    with audit_captured() as records, pytest.raises(ToolForbidden, match="admin group"):
        run(B03.RERENDER_WORDS, EDITOR_PERSON, site, story="story-1")
    assert site.requests == [] and records[0]["outcome"] == "refused" and records[0]["person"] == "ed@example.test"


@pytest.mark.parametrize("through", ["cli", None])
@pytest.mark.parametrize("words,principal", [(B03.RERENDER_WORDS, ADMIN_AGENT), (B03.UPDATE_LIVE_WORDS, EDITOR_AGENT)])
def test_an_agent_may_not_force_the_path_cap_on_either_surface(words, principal, through):
    site = SiteWithOnlyTheRefreshMutation({"ok": True})
    instruction = INSTRUCTION if words == B03.RERENDER_WORDS else {}
    with pytest.raises(ToolForbidden, match="--force-paths from an agent"):
        run(words, principal, site, through=through, admin=principal is ADMIN_AGENT, story="story-1", run=True, forcePaths=40, **instruction)
    assert site.requests == []


def test_a_person_may_force_the_path_cap_and_the_number_goes_to_the_server():
    site = SiteWithOnlyTheRefreshMutation({"ok": True})
    run(B03.UPDATE_LIVE_WORDS, EDITOR_PERSON, site, story="story-1", run=True, forcePaths=40)
    assert site.requests[0]["forcePaths"] == 40


def test_the_servers_refusal_over_the_cap_is_answered_and_not_retried():
    refusal = {"ok": False, "error": {"code": "over_path_cap", "message": "30 paths is over the cap of 25 paths per call."}}
    site = SiteWithOnlyTheRefreshMutation(refusal)
    answer = run(B03.UPDATE_LIVE_WORDS, EDITOR_AGENT, site, story="story-1", run=True)
    assert answer["ok"] is False and answer["exitCode"] == 2 and "over the cap of 25" in answer["text"] and len(site.requests) == 1


def test_an_agent_rerender_quotes_the_instruction_and_the_record_names_both():
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run(B03.RERENDER_WORDS, ADMIN_AGENT, SiteWithOnlyTheRefreshMutation(JOB), admin=True, story="story-1")
    with audit_captured() as records:
        run(B03.RERENDER_WORDS, ADMIN_AGENT, SiteWithOnlyTheRefreshMutation({"ok": True, **JOB}), admin=True, story="story-1", run=True, **INSTRUCTION)
    assert (records[0]["person"], records[0]["agentSubject"], records[0]["onInstructionOf"], records[0]["outcome"]) == ("ada@example.test", "agent-1", "Ada", "done")


def test_a_hosted_rerender_starts_the_job_and_names_the_status_command_without_waiting():
    site = SiteWithOnlyTheRefreshMutation({"ok": True, "rendered": {"scheduled": True, "requested": 1}, **JOB})
    answer = run(B03.RERENDER_WORDS, ADMIN_PERSON, site, admin=True, story="story-1", run=True)
    assert len(site.requests) == 1 and site.requests[0]["async"] is True
    assert answer["exitCode"] == 0 and "papyrus system pages rerender --run --story story-1 --status" in answer["text"]


def test_the_command_line_follows_the_job_to_its_end(monkeypatch):
    from .. import projection_trigger

    monkeypatch.setattr(projection_trigger, "poll_job", lambda job, ask, **_: ask())
    done = {"ok": True, "jobKey": JOB["jobKey"], "job": {"jobId": "job-1", "state": "done", "rendered": {"ok": True, "count": 2}, "invalidation": {"ok": True, "status": "invalidated"}}}
    site = SiteWithOnlyTheRefreshMutation({"ok": True, **JOB}, done)
    answer = run(B03.RERENDER_WORDS, ADMIN_PERSON, site, through="cli", admin=True, story="story-1", run=True)
    assert answer["exitCode"] == 0 and "wrote 2 pages" in answer["text"] and site.requests[1]["jobStatus"] is True


def test_a_job_still_running_is_not_reported_as_a_failure_on_the_hosted_tools():
    site = SiteWithOnlyTheRefreshMutation({"ok": True, "jobKey": JOB["jobKey"], "job": {"jobId": "job-1", "state": "running"}})
    answer = run(B03.RERENDER_WORDS, ADMIN_PERSON, site, admin=True, story="story-1", status=True)
    assert answer["exitCode"] == 5 and "ok" not in answer and "STILL RUNNING, not failed" in answer["text"]


@pytest.mark.parametrize("error,known", [(GraphQLTimeoutError("no answer"), False), (GraphQLRequestError("Execution timed out."), False), (GraphQLRequestError("Not Authorized"), True)])
def test_an_update_that_outlasts_its_request_is_not_known_and_any_other_error_stands(error, known):
    site = SiteWithOnlyTheRefreshMutation(error)
    with pytest.raises(GraphQLRequestError) if known else nullcontext():
        answer = run(B03.UPDATE_LIVE_WORDS, EDITOR_PERSON, site, story="story-1", run=True)
        assert answer["exitCode"] == 5 and "OUTCOME NOT KNOWN" in answer["text"] and "papyrus system pages inspect --story story-1" in answer["text"]


def test_a_longer_live_page_check_than_a_request_allows_is_refused_before_anything_runs():
    site = SiteWithOnlyTheRefreshMutation({"ok": True})
    with pytest.raises(InvalidArgument, match="at most 10"):
        run(B03.UPDATE_LIVE_WORDS, EDITOR_PERSON, site, story="story-1", run=True, verifySeconds=60)
    assert site.requests == []


def test_inspect_takes_no_repair_flag_and_never_names_one():
    site = SiteWithOnlyTheRefreshMutation({"ok": False, "verdict": "PUBLISHED BUT NEVER RE-PROJECTED. Run: papyrus system pages update-live --story story-1 (or inspect --fix)."})
    with pytest.raises(InvalidArgument):
        run(B03.INSPECT_WORDS, EDITOR_PERSON, site, story="story-1", fix=True)
    assert site.requests == []
    answer = run(B03.INSPECT_WORDS, EDITOR_PERSON, site, story="story-1", json=True)
    assert site.requests == [{"operation": "site_inspect", "storyLineageId": "story-1"}]
    assert "--fix" not in answer["text"] and answer["json"]["verdict"].endswith("update-live --story story-1.")


def test_a_hosted_call_stays_on_the_callers_token_whatever_lane_the_function_runs_in(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    site = SiteWithOnlyTheRefreshMutation({"ok": True, "verdict": "EVERYTHING CURRENT"})
    assert run(B03.INSPECT_WORDS, EDITOR_PERSON, site, story="story-1")["exitCode"] == 0 and len(site.requests) == 1
