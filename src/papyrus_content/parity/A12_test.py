"""Work item A12 on a fake site that enforces the schema's group rules, with every way to reach AWS made to raise."""
import io
import json

import pytest

from .. import command_registry, grammar_cli
from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..graphql_authoring import PapyrusGraphQLAuthoringClient
from . import A12
from .audit import audit_captured
from .roles import ADMIN, EDITOR

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "do it"}
ALL_WORDS = (A12.UNPIN_WORDS, A12.HOLD_WORDS, A12.RELEASE_WORDS, A12.EXCLUDE_VOTES_WORDS, A12.RESTORE_VOTES_WORDS, A12.LIST_VOTE_ALERTS_WORDS, A12.EXPORT_FEEDBACK_WORDS)
ADMIN_WORDS = (A12.EXCLUDE_VOTES_WORDS, A12.RESTORE_VOTES_WORDS)

PROPOSAL_ROW = {"id": "proposal-1", "kind": "rename", "title": "Rename the topic", "summary": "", "body": "text", "targets": "[]", "evidence": None, "proposer": "reader",
                "state": "editor_review", "history": "[]", "communityResult": None, "pinned": False, "held": False, "override": None, "exclusions": None,
                "needsLook": json.dumps({"reasons": [{"label": "Vote spike", "detail": "40 votes in an hour"}]}), "createdAt": "2026-12-01T00:00:00Z"}
COMMENT_ROWS = [
    {"id": "c1", "subjectKey": "story-key", "readerId": "r1", "body": "Clear and fair.", "parentId": None, "ratingContext": json.dumps({"dimension": "real", "value": 4}),
     "state": "visible", "editedAt": None, "deletedAt": None, "createdAt": "2026-12-02T00:00:00Z", "updatedAt": "2026-12-02T00:00:00Z"},
    {"id": "c0", "subjectKey": "story-key", "readerId": "r2", "body": "Older.", "parentId": None, "ratingContext": None,
     "state": "visible", "editedAt": None, "deletedAt": None, "createdAt": "2026-11-01T00:00:00Z", "updatedAt": "2026-11-01T00:00:00Z"},
]


class FakeSite(PapyrusGraphQLAuthoringClient):
    """A signed-in client whose site admits the editor and admin groups to the proposal mutation and the staff-only reads, as the schema declares."""

    def __init__(self, group):
        self.group, self.header_factory, self.tenant_id = group, lambda payload: {}, None
        self.sent = []

    def graphql(self, query, variables=None):
        self.sent.append((query, variables))
        if "editProposal" in query:
            action = (variables or {}).get("action")
            return {"editProposal": {"status": "ok", "id": (variables or {}).get("exclusionId") or "exclusion-1" if action == "exclude_votes" else (variables or {})["proposalId"]}}
        if "listProposals" in query:
            return {"listProposals": {"items": [PROPOSAL_ROW], "nextToken": None}}
        if "listReaderComments" in query:
            return {"listReaderComments": {"items": COMMENT_ROWS, "nextToken": None}}
        return {}


@pytest.fixture(autouse=True)
def amazon_is_unreachable(monkeypatch):
    def refuse(*arguments, **options):
        raise AssertionError("A12 reached AWS")

    import boto3
    import botocore.session

    for target in (boto3.client, boto3.resource, boto3.session.Session, botocore.session.Session):
        monkeypatch.setattr(target.__module__ + "." + target.__qualname__, refuse, raising=False)
    monkeypatch.setattr(boto3, "client", refuse)
    monkeypatch.setattr(boto3, "resource", refuse)
    monkeypatch.setattr(boto3.session, "Session", refuse)


def staff_of(group="editor"):
    staff = StaffReads(client=FakeSite(group))
    staff.site_admin = group == "admin"
    return staff


def verb_of(words):
    return BY_PATH[tuple(words.split())]


def run(words, arguments, *, group="editor", principal=PERSON):
    staff = staff_of(group)
    return run_command(principal, verb_of(words), arguments, staff=staff), staff.client


def test_every_verb_of_the_item_is_registered_on_a_command_that_runs_the_caller_token():
    for words in ALL_WORDS:
        verb = verb_of(words)
        assert not verb.cli_function and verb.route in BY_ROUTE and words in command_registry.PARITY.declarations
        assert words in StaffReads.available_commands


def test_the_vote_exclusion_verbs_declare_admin_and_the_rest_editor():
    roles = {words: declaration.least_role for words, declaration in A12.MOVED.items()}
    assert {words for words, role in roles.items() if role == ADMIN} == set(ADMIN_WORDS)
    assert {role for words, role in roles.items() if words not in ADMIN_WORDS} == {EDITOR} and len(roles) == 7


def test_an_editor_unpins_holds_and_releases_a_proposal_on_their_token():
    for words, action in ((A12.UNPIN_WORDS, "unpin"), (A12.HOLD_WORDS, "hold"), (A12.RELEASE_WORDS, "release")):
        answer, site = run(words, {"proposal": "proposal-1"})
        assert answer["exitCode"] == 0 and "proposal-1" in answer["text"]
        assert site.sent[-1][1] == {"proposalId": "proposal-1", "action": action}


def test_the_json_answer_is_the_same_text_parsed():
    answer, _ = run(A12.HOLD_WORDS, {"proposal": "proposal-1", "json": True})
    assert answer["json"] == json.loads(answer["text"]) and answer["json"]["ok"] is True


def test_an_editor_lists_the_vote_alerts_with_their_reasons():
    answer, _ = run(A12.LIST_VOTE_ALERTS_WORDS, {})
    assert "Vote spike: 40 votes in an hour" in answer["text"]
    parsed, _ = run(A12.LIST_VOTE_ALERTS_WORDS, {"json": True})
    assert parsed["json"]["count"] == 1


def test_an_editor_is_refused_excluding_votes_with_one_plain_message_and_nothing_is_sent():
    staff = staff_of("editor")
    with pytest.raises(ToolForbidden, match="admin group"):
        run_command(PERSON, verb_of(A12.EXCLUDE_VOTES_WORDS), {"proposal": "proposal-1", "rule": "new-accounts-24h"}, staff=staff)
    assert staff.client.sent == []


def test_an_admin_excludes_and_restores_votes_and_the_exclusion_id_comes_back():
    excluded, site = run(A12.EXCLUDE_VOTES_WORDS, {"proposal": "proposal-1", "rule": "new-accounts-24h"}, group="admin")
    assert excluded["text"].split("\t")[-1].strip() == "exclusion-1"
    assert site.sent[-1][1] == {"proposalId": "proposal-1", "action": "exclude_votes", "rule": "new-accounts-24h"}
    restored, site = run(A12.RESTORE_VOTES_WORDS, {"proposal": "proposal-1", "exclusion": "exclusion-1"}, group="admin")
    assert restored["exitCode"] == 0 and site.sent[-1][1]["action"] == "undo_exclusion"


def test_an_editor_is_refused_restoring_votes():
    with pytest.raises(ToolForbidden, match="admin group"):
        run(A12.RESTORE_VOTES_WORDS, {"proposal": "proposal-1", "exclusion": "exclusion-1"})


def test_an_agent_excluding_votes_quotes_whose_instruction_it_followed():
    arguments = {"proposal": "proposal-1", "rule": "new-accounts-24h"}
    with pytest.raises(InvalidArgument, match="--on-instruction-of and --quote"):
        run(A12.EXCLUDE_VOTES_WORDS, arguments, group="admin", principal=AGENT)
    answer, _ = run(A12.EXCLUDE_VOTES_WORDS, {**arguments, **INSTRUCTION}, group="admin", principal=AGENT)
    assert answer["exitCode"] == 0


def test_the_feedback_export_returns_the_file_in_the_answer_and_honours_since():
    answer, _ = run(A12.EXPORT_FEEDBACK_WORDS, {"since": "2026-12-01T00:00:00Z"})
    lines = [json.loads(line) for line in answer["out"].splitlines()]
    assert [line["commentId"] for line in lines] == ["c1"] and lines[0]["rating"] == {"dimension": "real", "value": 4}


def test_the_feedback_export_refuses_a_malformed_since_plainly():
    with pytest.raises(InvalidArgument, match="ISO time"):
        run(A12.EXPORT_FEEDBACK_WORDS, {"since": "yesterday"})


def test_the_record_of_who_acted_names_the_person_and_the_agent():
    with audit_captured() as records:
        run(A12.HOLD_WORDS, {"proposal": "proposal-1"}, principal=AGENT)
        run(A12.HOLD_WORDS, {"proposal": "proposal-1"})
    agent, person = records
    assert agent["person"] == "ed@example.test" and agent["actorKind"] == "agent" and agent["agentSubject"] == "agent-1" and agent["role"] == EDITOR
    assert person["actorKind"] == "person" and person["words"] == A12.HOLD_WORDS and person["outcome"] == "done"


def test_the_hosted_tools_refuse_the_flags_that_choose_a_sign_in():
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run(A12.LIST_VOTE_ALERTS_WORDS, {"auth": "iam"})


def test_the_command_line_runs_a_verb_signed_in_and_prints_what_the_function_printed(monkeypatch):
    monkeypatch.setattr(grammar_cli, "_site_for", lambda verb, site: None)
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: False)
    out = io.StringIO()
    code = grammar_cli.run(["readers", "hold-proposal", "proposal-1"], client=FakeSite("editor"), out=out)
    assert code == 0 and "hold\tproposal-1" in out.getvalue()


def test_the_answer_is_the_same_on_the_command_line_and_the_hosted_tools():
    hosted = run_command(PERSON, verb_of(A12.LIST_VOTE_ALERTS_WORDS), {}, staff=staff_of())
    cli_staff = staff_of()
    cli_staff.through, cli_staff.local_inputs = "cli", {}
    cli = run_command(PERSON, verb_of(A12.LIST_VOTE_ALERTS_WORDS), {}, staff=cli_staff)
    assert hosted["text"] == cli["text"] and hosted["exitCode"] == cli["exitCode"] == 0
