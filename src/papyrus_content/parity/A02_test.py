import io
import json
from types import SimpleNamespace

import pytest

from .. import grammar_cli
from ..command_registry import BY_PATH, BY_ROUTE, GRAMMAR, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from .A02 import MOVED, VERBS
from .audit import audit_captured
from .roles import ADMIN, EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-2", is_agent=True, delegated_by="ada@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
ACTION_VERBS = ("claim", "release", "complete", "cancel", "reopen")
MUTATION_FIELDS = {"claim": "claimAssignment", "release": "releaseAssignment", "complete": "completeAssignment", "cancel": "cancelAssignment", "reopen": "reopenAssignment"}
STATUS_AFTER = {"claim": "claimed", "release": "open", "complete": "completed", "cancel": "canceled", "reopen": "open"}
ALL_WORDS = {f"assignments {verb}" for verb in (*ACTION_VERBS, "for-object", "events", "research-packets", "copywriting-output", "apply-reporting-packet")}
ADMIN_WORDS = {"assignments apply-reporting-packet"}
EDITOR_WORDS = ALL_WORDS - ADMIN_WORDS
REPORTING_PACKET = json.dumps({"summary": "The mill sold in 1962.", "editorRecommendation": "hold", "section_key": "news", "knowledge_blocked_reason": "no knowledge on the fake site"})


class FakeSite:
    """A site client that answers the calls the assignment functions make, and records every request it was sent."""

    tenant_id = None

    def __init__(self):
        self.assignment = {"id": "assignment-7", "status": "open", "assignmentTypeKey": "research.multi", "queueKey": "research", "title": "Who owns the old mill",
                           "itemLineageId": "story-1", "metadata": {"assignmentKind": "research"}}
        self.events = [{"assignmentId": "assignment-7", "createdAt": "2026-12-02", "eventType": "claimed", "fromStatus": "open", "toStatus": "claimed", "note": "mine"},
                       {"assignmentId": "assignment-7", "createdAt": "2026-12-01", "eventType": "created", "fromStatus": "", "toStatus": "open", "note": ""},
                       {"assignmentId": "assignment-8", "createdAt": "2026-12-01", "eventType": "created", "fromStatus": "", "toStatus": "open", "note": ""}]
        self.requests = []

    def get_record(self, model, identifier):
        return self.assignment if model == "Assignment" and identifier == self.assignment["id"] else None

    def get_records_by_id(self, model, identifiers):
        return {identifier: self.assignment for identifier in identifiers if model == "Assignment" and identifier == self.assignment["id"]}

    def list_records(self, model):
        return self.events if model == "AssignmentEvent" else []

    def list_semantic_relations_by_object_state(self, state_key):
        if state_key != "story#story-1#current":
            return []
        return [{"relationState": "current", "objectStateKey": state_key, "subjectKind": "assignment", "subjectId": "assignment-7", "predicate": "requests_work_on"}]

    def list_assignments_by_type_status_and_created_at(self, assignment_type):
        return []

    def list_by_index(self, index, key, **options):
        return []

    def list_semantic_relations_by_subject_state(self, state_key):
        return []

    def graphql(self, query, variables):
        self.requests.append(variables)
        field = next(name for name in MUTATION_FIELDS.values() if name in query)
        action = next(verb for verb, name in MUTATION_FIELDS.items() if name == field)
        return {field: {"ok": True, "status": STATUS_AFTER[action], "assignmentId": variables["assignmentId"]}}


@pytest.fixture(autouse=True)
def signed_in_lane(monkeypatch):
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    monkeypatch.setattr("socket.socket", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("a network socket was opened")))
    import boto3

    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("boto3 was reached")))
    monkeypatch.setattr(boto3, "Session", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("boto3 was reached")))


def staff_for(site, *, site_admin=False):
    staff = StaffReads(client=site)
    staff.site_admin = site_admin
    return staff


def verb_of(words):
    return next(verb for verb in GRAMMAR if verb.words == words)


def run_hosted(words, principal=EDITOR_PERSON, site=None, **arguments):
    return run_command(principal, verb_of(words), arguments, staff=staff_for(site or FakeSite()))


def run_on_the_command_line(monkeypatch, line, site):
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: EDITOR_PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: False)
    out = io.StringIO()
    code = grammar_cli.run(line, client=site, out=out)
    return code, out.getvalue()


def test_the_module_moves_the_ten_assignment_verbs_with_the_role_the_site_already_gives_and_no_tenant_or_shared_stack_offer():
    assert set(MOVED) == ALL_WORDS and {verb.words for verb in VERBS} == ALL_WORDS
    assert {words for words, declaration in MOVED.items() if declaration.least_role == ADMIN} == ADMIN_WORDS
    assert {words for words, declaration in MOVED.items() if declaration.least_role == EDITOR} == EDITOR_WORDS
    assert not any(declaration.offered_on_shared_stack or declaration.offered_on_tenant_backend_without_owned_rows for declaration in MOVED.values())
    assert ALL_WORDS <= PARITY.withheld_words(shared_stack=True, tenant=None, single_publication=False)
    assert ALL_WORDS <= PARITY.withheld_words(shared_stack=False, tenant="acme", single_publication=False)
    assert not ALL_WORDS & PARITY.withheld_words(shared_stack=False, tenant=None, single_publication=False)


def test_each_moved_verb_is_a_registered_command_now_and_no_longer_a_command_line_function():
    for words in ALL_WORDS:
        verb = verb_of(words)
        assert verb.route in BY_ROUTE and not verb.cli_function, words


@pytest.mark.parametrize("action", ACTION_VERBS)
def test_a_status_verb_asks_the_data_api_on_the_callers_client_and_the_command_line_prints_the_same_text(monkeypatch, action):
    hosted = run_hosted(f"assignments {action}", assignment="assignment-7", note="why")
    assert hosted["exitCode"] == 0 and hosted["text"] == f"assignment\t{action}\tassignment-7\topen->{STATUS_AFTER[action]}\n"
    site = FakeSite()
    code, printed = run_on_the_command_line(monkeypatch, ["assignments", action, "--assignment", "assignment-7", "--note", "why"], site)
    assert code == 0 and printed == hosted["text"]
    assert site.requests[0]["assignmentId"] == "assignment-7" and site.requests[0]["note"] == "why"


def test_a_status_verb_answers_the_same_result_on_both_surfaces_when_json_is_asked_for(monkeypatch):
    hosted = run_hosted("assignments complete", assignment="assignment-7")
    code, printed = run_on_the_command_line(monkeypatch, ["assignments", "complete", "--assignment", "assignment-7", "--json"], FakeSite())
    assert code == 0 and json.loads(printed)["result"] == hosted
    asked = run_hosted("assignments complete", assignment="assignment-7", json=True)
    assert asked["json"] == {"ok": True, "command": "assignments complete", "assignmentId": "assignment-7", "previousStatus": "open", "status": "completed"}


def test_a_claim_names_no_assignee_so_the_server_records_the_signed_in_person_from_the_token():
    site = FakeSite()
    run_hosted("assignments claim", site=site, assignment="assignment-7")
    assert site.requests[0]["actorSub"] is None and "assigneeKey" not in site.requests[0]


def test_an_unknown_assignment_is_one_plain_message_on_the_hosted_tools():
    with pytest.raises(InvalidArgument, match="Assignment assignment-9 was not found"):
        run_hosted("assignments release", assignment="assignment-9")


def test_events_are_listed_oldest_first_for_one_assignment():
    answer = run_hosted("assignments events", assignment="assignment-7")
    assert answer["text"] == "2026-12-01\tcreated\t->open\t\n2026-12-02\tclaimed\topen->claimed\tmine\nassignments\tevents\tassignment-7\t2\n"


def test_for_object_lists_the_assignments_that_request_work_on_one_record(monkeypatch):
    hosted = run_hosted("assignments for-object", kind="story", lineage="story-1")
    assert hosted["text"] == "open\tassignment-7\tresearch.multi\tWho owns the old mill\n"
    code, printed = run_on_the_command_line(monkeypatch, ["assignments", "for-object", "--kind", "story", "--lineage", "story-1"], FakeSite())
    assert code == 0 and printed == hosted["text"]
    assert run_hosted("assignments for-object", kind="story", lineage="story-2")["text"] == ""


def test_the_packet_and_copywriting_reads_answer_with_no_rows_on_an_assignment_with_none():
    packets = run_hosted("assignments research-packets", assignment="assignment-7", json=True)
    assert packets["json"]["count"] == 0 and packets["json"]["assignmentId"] == "assignment-7"
    output = run_hosted("assignments copywriting-output", json=True)
    assert output["json"] == {"ok": True, "count": 0, "copywritingAssignments": []}


def test_a_reporting_packet_arrives_as_the_body_and_a_dry_run_writes_nothing():
    site = FakeSite()
    arguments = {"assignment": "assignment-7", "dryRun": True, "body": REPORTING_PACKET}
    answer = run_command(ADMIN_PERSON, verb_of("assignments apply-reporting-packet"), arguments, staff=staff_for(site, site_admin=True))
    assert answer["exitCode"] == 0 and "dry-run" in answer["text"] and site.requests == []
    with pytest.raises(InvalidArgument, match="reporting-json"):
        run_command(ADMIN_PERSON, verb_of("assignments apply-reporting-packet"), {"assignment": "assignment-7", "dryRun": True}, staff=staff_for(site, site_admin=True))


def test_a_reporting_packet_is_refused_for_an_editor_and_an_admins_agent_quotes_its_instruction():
    site = FakeSite()
    verb = verb_of("assignments apply-reporting-packet")
    arguments = {"assignment": "assignment-7", "dryRun": True, "body": REPORTING_PACKET}
    with audit_captured() as records, pytest.raises(ToolForbidden, match="admin group"):
        run_command(EDITOR_PERSON, verb, arguments, staff=staff_for(site))
    assert records[-1]["outcome"] == "refused" and site.requests == []
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run_command(ADMIN_AGENT, verb, arguments, staff=staff_for(site, site_admin=True))
    instructed = {**arguments, "onInstructionOf": "Ada", "quote": "file the packet"}
    assert run_command(ADMIN_AGENT, verb, instructed, staff=staff_for(site, site_admin=True))["exitCode"] == 0


def test_the_hosted_tools_take_no_flag_that_chooses_a_sign_in_or_a_backend():
    for flag in ("auth", "backend", "tenant"):
        with pytest.raises(InvalidArgument, match=f"Unknown argument: '{flag}'"):
            run_hosted("assignments claim", assignment="assignment-7", **{flag: "x"})


def test_an_editor_is_not_refused_a_verb_the_site_already_lets_an_editor_run():
    for words in EDITOR_WORDS:
        assert PARITY.declarations[words].least_role == EDITOR
    assert run_hosted("assignments release", assignment="assignment-7")["exitCode"] == 0


def test_a_call_names_the_person_and_the_agent_and_never_an_argument_value():
    with audit_captured() as records:
        run_hosted("assignments claim", principal=EDITOR_AGENT, assignment="assignment-7", note="secret note")
    record = records[0]
    assert record["words"] == "assignments claim" and record["outcome"] == "done" and record["writes"] is True
    assert record["person"] == "ed@example.test" and record["actorKind"] == "agent" and record["agentSubject"] == "agent-1"
    assert record["role"] == EDITOR and "secret note" not in json.dumps(record)


def test_a_person_without_an_agent_is_recorded_as_the_person():
    with audit_captured() as records:
        run_hosted("assignments events", assignment="assignment-7")
    assert records[0]["actorKind"] == "person" and records[0]["agentSubject"] is None and records[0]["writes"] is False
