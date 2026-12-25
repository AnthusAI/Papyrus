import json
import sys

import pytest

from .. import command_registry
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import A01
from .audit import audit_captured

EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "do it"}

VERBS_OF_THE_ITEM = ("reviews raise", "reviews withdraw", "reviews wait", "reviews list-steering", "reviews mark-applied", "reviews show-recipients",
                     "reviews set-recipients", "reviews list-submissions")
EDITOR_VERBS = ("reviews raise", "reviews withdraw", "reviews wait", "reviews list-steering", "reviews mark-applied", "reviews list-submissions")
ADMIN_VERBS = ("reviews show-recipients", "reviews set-recipients")


class FakeSite:
    """A site that enforces the schema's group rules for the review models: editors read recipient rules and write requests; only admins write rules or list users."""

    def __init__(self, *, admin=False):
        self.admin, self.tables, self.endpoint, self.tenant_id = admin, {}, "https://site.test/graphql", None
        self.tables["Message"] = []

    def _table(self, model):
        return self.tables.setdefault(model, {})

    def get_record(self, model, record_id):
        return self._table(model).get(record_id)

    def create_record(self, model, row):
        if model == "ReviewRecipientRule" and not self.admin:
            raise PermissionError("not authorized")
        self._table(model)[row["id"]] = dict(row)

    def update_record(self, model, row):
        if model == "ReviewRecipientRule" and not self.admin:
            raise PermissionError("not authorized")
        self._table(model)[row["id"]].update(row)

    def update_record_if(self, model, row, condition):
        self._table(model)[row["id"]].update(row)
        return True

    def list_by_index(self, index, key):
        return [row for row in self._table("ReviewRequest").values() if row.get("reviewStateKey") == key]

    def list_records(self, model):
        if model == "UserRoleAssignment" and not self.admin:
            raise PermissionError("not authorized")
        return list(self._table(model).values())

    def graphql(self, query, variables):
        rows = [row for row in self.tables["Message"] if row["messageKind"] == variables["messageKind"]]
        return {"listMessagesByKindAndCreatedAt": {"items": rows, "nextToken": None}}


@pytest.fixture(autouse=True)
def no_aws(monkeypatch):
    class Poisoned:
        def __getattr__(self, name):
            raise AssertionError("boto3 was used")

    monkeypatch.setitem(sys.modules, "boto3", Poisoned())
    monkeypatch.delenv("PAPYRUS_ACTOR_LABEL", raising=False)


def staff_for(site, *, through=None):
    staff = StaffReads(client=site)
    staff.site_admin = site.admin
    if through:
        staff.through = through
    return staff


def verb_of(words):
    return next(verb for verb in command_registry.GRAMMAR if verb.words == words)


def run(words, site, principal=EDITOR_PERSON, through=None, **arguments):
    return run_command(principal, verb_of(words), arguments, staff=staff_for(site, through=through))


def raised(site, **extra):
    return run("reviews raise", site, subjectType="story", subjectId="story-1", mode="soft_review", reason="Check the dates", **extra)


def test_every_verb_of_the_item_is_registered_and_declared_with_the_stated_role():
    assert set(A01.MOVED) == set(VERBS_OF_THE_ITEM)
    for words in EDITOR_VERBS:
        assert A01.MOVED[words].least_role == "editor", words
    for words in ADMIN_VERBS:
        assert A01.MOVED[words].least_role == "admin", words
    for words in VERBS_OF_THE_ITEM:
        verb = verb_of(words)
        assert not verb.cli_function and verb.route and verb.lane == "editorial"
        assert words in command_registry.PARITY.declarations


def test_an_editor_raises_waits_withdraws_and_marks_applied_on_their_own_sign_in():
    site = FakeSite()
    answer = raised(site)
    assert answer["exitCode"] == 0 and "soft_review" in answer["text"]
    request_id = answer["text"].split("\t")[1]
    assert run("reviews wait", site, id=request_id, maxWaitSeconds=0.0, json=True)["json"]["result"]["outcome"] == "pending"
    withdrawn = run("reviews withdraw", site, id=request_id, note="no longer needed")
    assert "withdrawn" in withdrawn["text"]
    assert site.tables["ReviewRequest"][request_id]["state"] == "withdrawn"
    second = run("reviews raise", site, subjectType="story", subjectId="story-2", mode="flag", reason="Odd", json=True)["json"]["result"]
    site.tables["ReviewRequest"][second["id"]].update({"state": "answered", "reviewStateKey": "review#answered", "answer": json.dumps({"decision": "approve", "by": "ed", "at": "2026-12-01T00:00:00Z", "steer": "shorter"})})
    steering = run("reviews list-steering", site, json=True)["json"]["result"]
    assert [entry["requestId"] for entry in steering] == [second["id"]]
    applied = run("reviews mark-applied", site, id=second["id"], run="run-1")
    assert "reviews" in applied["text"] and site.tables["ReviewRequest"][second["id"]]["appliedIn"]


def test_the_record_of_who_acted_names_the_person_and_the_agent():
    site = FakeSite()
    answer = run("reviews raise", site, principal=EDITOR_AGENT, subjectType="story", subjectId="story-1", mode="flag", reason="Odd", json=True)["json"]["result"]
    assert answer["raisedBy"] == "agent-1 (agent of ed@example.test)"
    person = run("reviews raise", site, subjectType="story", subjectId="story-3", mode="flag", reason="Odd", json=True)["json"]["result"]
    assert person["raisedBy"] == "ed@example.test"
    withdrawn = run("reviews withdraw", site, id=person["id"], json=True)["json"]["result"]
    assert withdrawn["history"][-1]["by"] == "ed@example.test"
    with audit_captured() as records:
        run("reviews raise", site, principal=EDITOR_AGENT, subjectType="story", subjectId="story-4", mode="flag", reason="Odd")
    assert records[0]["outcome"] == "done" and "agent-1" in json.dumps(records[0]) and "ed@example.test" in json.dumps(records[0])


def test_the_actor_label_of_the_process_is_left_as_it_was(monkeypatch):
    monkeypatch.setenv("PAPYRUS_ACTOR_LABEL", "someone-else")
    run("reviews raise", FakeSite(), subjectType="story", subjectId="s", mode="flag", reason="Odd")
    import os

    assert os.environ["PAPYRUS_ACTOR_LABEL"] == "someone-else"


@pytest.mark.parametrize("words", ADMIN_VERBS)
def test_a_caller_below_the_stated_role_is_refused_with_one_plain_message(words):
    arguments = {"scope": "default", "roles": "admin"} if words.endswith("set-recipients") else {}
    with pytest.raises(ToolForbidden, match="admin group"):
        run(words, FakeSite(admin=False), **arguments)


def test_an_admin_sets_and_shows_who_is_told_and_an_agent_must_quote_the_instruction():
    site = FakeSite(admin=True)
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run("reviews set-recipients", site, principal=EDITOR_AGENT, scope="default", roles="admin")
    assert "recipients" in run("reviews set-recipients", site, principal=EDITOR_AGENT, scope="default", roles="admin", emails="a@example.test", **INSTRUCTION)["text"]
    shown = run("reviews show-recipients", site, json=True)["json"]["result"]
    assert shown["emails"] == ["a@example.test"] and shown["source"] != "site_owner"


def test_an_editor_lists_form_submissions():
    site = FakeSite()
    site.tables["Message"].append({"id": "m1", "messageKind": "form_submission", "status": "open", "summary": "Hello", "metadata": {}, "createdAt": "2026-12-01"})
    answer = run("reviews list-submissions", site, kind="form_submission", json=True)
    assert answer["json"]["count"] == 1


def test_a_wait_on_the_hosted_tools_is_one_bounded_poll_and_answers_pending():
    site = FakeSite()
    request_id = raised(site)["text"].split("\t")[1]
    answer = run("reviews wait", site, id=request_id, maxWaitSeconds=0)
    assert "pending" in answer["text"] and answer["exitCode"] == 0
    assert A01._bounded_for_a_hosted_call(["--id", "x", "--max-wait-seconds", "600"]) == ["--id", "x", "--max-wait-seconds", "12.0", "--poll-seconds", "2.0"]


def test_a_pending_wait_on_the_command_line_still_surfaces_as_before():
    from ..review_requests import ReviewStillOpen

    site = FakeSite()
    request_id = raised(site)["text"].split("\t")[1]
    with pytest.raises(ReviewStillOpen):
        run("reviews wait", site, through="cli", id=request_id, maxWaitSeconds=0.0)


def test_a_deadline_is_refused_plainly_on_the_hosted_tools_and_asks_for_no_aws_on_a_deadline_free_raise():
    with pytest.raises(InvalidArgument, match="deadline"):
        raised(FakeSite(), deadlineDays=2)
    assert raised(FakeSite())["exitCode"] == 0


def test_the_hosted_tools_refuse_the_flags_that_choose_a_sign_in():
    with pytest.raises(InvalidArgument, match="Unknown argument: 'auth'"):
        run("reviews list-steering", FakeSite(), auth="iam")


def test_reviews_list_raised_by_stays_a_command_line_only_argument_until_the_runner_changes():
    with pytest.raises(InvalidArgument, match="Unknown argument: 'raisedBy'"):
        run_command(EDITOR_PERSON, verb_of("reviews list"), {"subjectType": "story", "subjectId": "s", "raisedBy": "x"}, staff=staff_for(FakeSite()))
