"""Work item A13 on a fake site that enforces the schema's group rules for topic sets, with every way to reach AWS made to raise."""
import io
import json

import pytest

from .. import command_registry, grammar_cli
from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..graphql_authoring import GraphQLRequestError, PapyrusGraphQLAuthoringClient
from . import A13
from .audit import audit_captured
from .roles import ADMIN, EDITOR

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "do it"}
ALL_WORDS = (*A13.EXPORT_WORDS, *A13.DRAFT_EDIT_WORDS, A13.PROMOTE_DRAFT_WORDS, A13.REVIEW_PROPOSAL_WORDS)
ADMIN_WORDS = (A13.PROMOTE_DRAFT_WORDS, A13.REVIEW_PROPOSAL_WORDS)
MODELS_AN_EDITOR_MAY_ONLY_READ = ("SteeringProposal",)
NOW = "2026-12-01T00:00:00Z"


def category(identifier, key, set_id, **fields):
    return {"id": identifier, "lineageId": f"lineage-{key}", "versionNumber": 1, "versionState": "current", "categorySetId": set_id, "corpusId": "corpus-1",
            "categoryKey": key, "displayName": key.title(), "status": "accepted", "aliases": [], "rank": 1, "depth": 0, "updatedAt": NOW, **fields}


def seeded_rows():
    return {
        "CategorySet": [{"id": "set-1", "lineageId": "topics", "versionNumber": 1, "versionState": "current", "status": "accepted", "corpusId": "corpus-1", "classifierId": "classifier-1",
                         "displayName": "Topics", "categoryCount": 2, "generatedAt": NOW, "updatedAt": NOW}],
        "Category": [category("cat-a", "alpha", "set-1"), category("cat-b", "beta", "set-1", rank=2)],
        "SteeringProposal": [{"id": "proposal-1", "categorySetId": "set-1", "corpusId": "corpus-1", "status": "proposed", "categoryKey": "gamma", "displayName": "Gamma",
                              "proposalKind": "category", "title": "Gamma", "proposedAt": NOW}],
        "SteeringDecision": [],
        "LexicalSteeringRule": [],
    }


class FakeSite(PapyrusGraphQLAuthoringClient):
    """A signed-in client over in-memory rows: editors and admins write topic sets, only reads of a SteeringProposal are allowed to an editor, and the site never needs AWS."""

    def __init__(self, group):
        self.group, self.header_factory, self.tenant_id = group, lambda payload: {}, None
        self.rows, self.writes, self.sent = seeded_rows(), [], []

    def graphql(self, query, variables=None):
        self.sent.append(query)
        return {}

    def primary_language(self):
        return "en"

    def list_records(self, model_name, **options):
        return [dict(row) for row in self.rows.get(model_name, [])]

    def get_record(self, model_name, record_id):
        return next((dict(row) for row in self.rows.get(model_name, []) if row["id"] == record_id), None)

    def upsert(self, model_name, input_payload):
        if self.group != "admin" and model_name in MODELS_AN_EDITOR_MAY_ONLY_READ:
            raise GraphQLRequestError("Not Authorized to access this mutation.")
        self.writes.append((model_name, input_payload["id"]))
        rows = self.rows.setdefault(model_name, [])
        existing = next((index for index, row in enumerate(rows) if row["id"] == input_payload["id"]), None)
        if existing is None:
            rows.append(dict(input_payload))
            return "created"
        rows[existing] = dict(input_payload)
        return "updated"

    def create_record(self, model_name, input_payload, *args, **options):
        return self.upsert(model_name, input_payload)

    def update_record(self, model_name, input_payload, *args, **options):
        return self.upsert(model_name, input_payload)

    def update_newsroom_summary(self, delta, **options):
        self.sent.append("mutation updateNewsroomSummary")
        return {}


@pytest.fixture(autouse=True)
def amazon_is_unreachable(monkeypatch):
    def refuse(*arguments, **options):
        raise AssertionError("A13 reached AWS")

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


def run(words, arguments, *, group="editor", principal=PERSON, staff=None):
    staff = staff or staff_of(group)
    return run_command(principal, verb_of(words), arguments, staff=staff), staff.client


def draft_of(group="editor"):
    staff = staff_of(group)
    run(A13.CREATE_DRAFT_WORDS, {"fromCategorySet": "set-1", "title": "Topics draft"}, staff=staff)
    return staff


def test_every_verb_of_the_item_is_registered_on_a_command_that_runs_the_caller_token():
    for words in ALL_WORDS:
        verb = verb_of(words)
        assert not verb.cli_function and verb.route in BY_ROUTE and words in command_registry.PARITY.declarations
        assert words in StaffReads.available_commands


def test_the_roles_follow_what_the_site_lets_an_editors_token_do():
    roles = {words: declaration.least_role for words, declaration in A13.MOVED.items()}
    assert {words for words, role in roles.items() if role == ADMIN} == set(ADMIN_WORDS)
    assert {words for words, role in roles.items() if role == EDITOR} == set(ALL_WORDS) - set(ADMIN_WORDS) and len(roles) == 10


def test_the_four_exports_come_back_as_files_in_the_answer():
    for words, arguments in ((A13.EXPORT_CATEGORY_SET_WORDS, {"categorySet": "set-1"}), (A13.EXPORT_CATEGORY_TREE_WORDS, {"categorySet": "set-1"}),
                             (A13.EXPORT_STEERING_FEEDBACK_WORDS, {"categorySet": "set-1"}), (A13.EXPORT_LEXICAL_STEERING_WORDS, {})):
        answer, site = run(words, arguments)
        assert answer["exitCode"] == 0 and isinstance(json.loads(answer["output"]), dict) and not site.writes


def test_the_category_set_export_lists_the_topics_of_the_set():
    answer, _ = run(A13.EXPORT_CATEGORY_SET_WORDS, {"categorySet": "set-1"})
    assert "2 categories" in answer["text"] and "alpha" in answer["output"] and "beta" in answer["output"]


def test_an_export_of_an_unknown_set_is_refused_plainly():
    with pytest.raises(InvalidArgument, match="was not found"):
        run(A13.EXPORT_CATEGORY_SET_WORDS, {"categorySet": "nope"})


def test_an_editor_creates_a_draft_of_the_current_set():
    answer, site = run(A13.CREATE_DRAFT_WORDS, {"fromCategorySet": "set-1", "title": "Topics draft"})
    assert answer["exitCode"] == 0 and "draft-create\ttopics-draft-v2\t2 topics" in answer["text"]
    assert ("CategorySet", "topics-draft-v2") in site.writes and sum(1 for model, _ in site.writes if model == "Category") == 2


def test_a_dry_run_creates_nothing():
    answer, site = run(A13.CREATE_DRAFT_WORDS, {"fromCategorySet": "set-1", "title": "Topics draft", "dryRun": True})
    assert "dry-run" in answer["text"] and not site.writes


def test_an_editor_adds_updates_and_archives_a_draft_topic():
    staff = draft_of()
    added, site = run(A13.ADD_DRAFT_TOPIC_WORDS, {"categorySet": "topics-draft-v2", "displayName": "Delta"}, staff=staff)
    assert "draft-add-topic" in added["text"] and "category.delta" in added["text"]
    new_id = next(row["id"] for row in site.rows["Category"] if row.get("categoryKey") == "category.delta")
    updated, _ = run(A13.UPDATE_DRAFT_TOPIC_WORDS, {"category": new_id, "displayName": "Delta Force"}, staff=staff)
    assert "draft-update-topic" in updated["text"]
    archived, _ = run(A13.ARCHIVE_DRAFT_TOPIC_WORDS, {"category": new_id}, staff=staff)
    assert "deprecated" in archived["text"] and next(row for row in site.rows["Category"] if row["id"] == new_id)["status"] == "deprecated"


def test_a_topic_of_a_set_that_is_not_a_draft_cannot_be_changed():
    with pytest.raises(InvalidArgument, match="requires a draft CategorySet"):
        run(A13.UPDATE_DRAFT_TOPIC_WORDS, {"category": "cat-a", "displayName": "Changed"})


def test_an_editor_is_refused_promoting_a_draft_and_an_admin_replaces_the_current_set():
    staff = draft_of("admin")
    with pytest.raises(ToolForbidden, match="admin group"):
        run(A13.PROMOTE_DRAFT_WORDS, {"categorySet": "topics-draft-v2"}, staff=staff_of("editor"))
    answer, site = run(A13.PROMOTE_DRAFT_WORDS, {"categorySet": "topics-draft-v2"}, group="admin", staff=staff)
    assert "draft-promote\ttopics-draft-v2\tcurrent" in answer["text"]
    states = {row["id"]: row["versionState"] for row in site.rows["CategorySet"]}
    assert states == {"set-1": "superseded", "topics-draft-v2": "current"}


def test_a_dry_run_promotion_changes_no_row():
    staff = draft_of("admin")
    before = len(staff.client.writes)
    answer, _ = run(A13.PROMOTE_DRAFT_WORDS, {"categorySet": "topics-draft-v2", "dryRun": True}, group="admin", staff=staff)
    assert "dry-run" in answer["text"] and len(staff.client.writes) == before


def test_an_agent_promoting_a_draft_quotes_whose_instruction_it_followed():
    staff = draft_of("admin")
    with pytest.raises(InvalidArgument, match="--on-instruction-of and --quote"):
        run(A13.PROMOTE_DRAFT_WORDS, {"categorySet": "topics-draft-v2"}, staff=staff, principal=AGENT)
    answer, _ = run(A13.PROMOTE_DRAFT_WORDS, {"categorySet": "topics-draft-v2", **INSTRUCTION}, staff=staff, principal=AGENT)
    assert answer["exitCode"] == 0


def test_an_editor_is_refused_reviewing_a_proposal_and_an_admin_rejects_it():
    with pytest.raises(ToolForbidden, match="admin group"):
        run(A13.REVIEW_PROPOSAL_WORDS, {"proposal": "proposal-1", "action": "reject"})
    answer, site = run(A13.REVIEW_PROPOSAL_WORDS, {"proposal": "proposal-1", "action": "reject"}, group="admin")
    assert answer["exitCode"] == 0 and site.get_record("SteeringProposal", "proposal-1")["status"] == "rejected"
    assert any(model == "SteeringDecision" for model, _ in site.writes)


def test_a_site_that_refuses_an_editors_proposal_write_is_not_bypassed_by_the_adapter():
    with pytest.raises(GraphQLRequestError):
        FakeSite("editor").upsert("SteeringProposal", {"id": "proposal-1"})


def test_the_record_of_who_acted_names_the_person_and_the_agent():
    with audit_captured() as records:
        run(A13.CREATE_DRAFT_WORDS, {"fromCategorySet": "set-1", "title": "By an agent"}, principal=AGENT)
        run(A13.CREATE_DRAFT_WORDS, {"fromCategorySet": "set-1", "title": "By a person"})
    agent, person = records
    assert agent["person"] == "ed@example.test" and agent["actorKind"] == "agent" and agent["agentSubject"] == "agent-1" and agent["role"] == EDITOR
    assert person["actorKind"] == "person" and person["words"] == A13.CREATE_DRAFT_WORDS and person["outcome"] == "done"


def test_the_hosted_tools_refuse_the_flags_that_choose_a_sign_in():
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run(A13.EXPORT_CATEGORY_SET_WORDS, {"categorySet": "set-1", "auth": "iam"})


def test_the_command_line_runs_a_verb_signed_in_and_writes_the_file_the_flag_names(monkeypatch, tmp_path):
    monkeypatch.setattr(grammar_cli, "_site_for", lambda verb, site: None)
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: False)
    target = tmp_path / "set.json"
    out = io.StringIO()
    code = grammar_cli.run(["knowledge", "topics", "export-category-set", "--category-set", "set-1", "--output", str(target)], client=FakeSite("editor"), out=out)
    assert code == 0 and "alpha" in target.read_text() and "export\tcategory-set\tset-1" in out.getvalue()


def test_the_answer_is_the_same_on_the_command_line_and_the_hosted_tools():
    hosted = run_command(PERSON, verb_of(A13.EXPORT_CATEGORY_SET_WORDS), {"categorySet": "set-1"}, staff=staff_of())
    cli_staff = staff_of()
    cli_staff.through, cli_staff.local_inputs = "cli", {}
    cli = run_command(PERSON, verb_of(A13.EXPORT_CATEGORY_SET_WORDS), {"categorySet": "set-1"}, staff=cli_staff)
    assert hosted["exitCode"] == cli["exitCode"] == 0 and "2 categories" in hosted["text"] and "2 categories" in cli["text"]
