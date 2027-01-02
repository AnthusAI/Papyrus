"""Work item A06 on a fake site that enforces the schema's group rules, with every way to reach AWS made to raise."""
import io
import json

import pytest

from .. import command_registry, grammar_cli
from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..graphql_authoring import GraphQLRequestError, PapyrusGraphQLAuthoringClient
from . import A06
from .audit import audit_captured
from .roles import ADMIN, EDITOR

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "do it"}
ACTOR = {"actor": "human", "actorName": "Ed"}
EDITOR_RULES = ("applyKnowledgeReview", "createConceptLink")
ALL_WORDS = (A06.RENAME_WORDS, A06.EDIT_ALIASES_WORDS, A06.LINK_WORDS, A06.LIST_DUPLICATES_WORDS, A06.LIST_LABELS_WORDS, A06.WRITE_REGISTRY_WORDS,
             A06.IMPORT_RELATION_TYPES_WORDS, A06.NAME_CLUSTER_WORDS)


def node(key, name, **fields):
    return {"id": f"id-{key}", "lineageId": f"lin-{key}", "nodeKey": key, "displayName": name, "nodeKind": "person", "status": "accepted", "versionState": "current",
            "aliases": "[]", "updatedAt": "2026-12-01T00:00:00Z", **fields}


class FakeSite(PapyrusGraphQLAuthoringClient):
    """A signed-in client whose site refuses what the acting group may not do: editors may review and link Concepts, only admins may write the vocabulary rows."""

    def __init__(self, group):
        self.group, self.header_factory, self.tenant_id = group, lambda payload: {}, None
        self.nodes = [node("person--ada", "Ada Lovelace"), node("person--grace", "Grace Hopper"), node("person--ada-l", "Ada Lovelace", id="id-dup", lineageId="lin-dup")]
        self.sent = []

    def graphql(self, query, variables=None):
        self.sent.append(query)
        allowed = any(name in query for name in EDITOR_RULES)
        if "mutation" in query and not allowed and self.group != "admin":
            raise GraphQLRequestError("Not Authorized to access this mutation.")
        for name in EDITOR_RULES:
            if name in query:
                return {name: {"ok": True, "applied": len(json.loads((variables or {}).get("patches", "[]"))), "origin": "site", "outcome": "created", "relationId": "r1"}}
        return {}

    def primary_language(self):
        return "en"

    def list_records(self, model_name, **options):
        return list(self.nodes) if model_name == "SemanticNode" else []

    def get_record(self, model_name, record_id):
        return None

    def list_by_index(self, index_name, value=None, *arguments, **options):
        if index_name == "semanticNodesByNodeKey":
            return [row for row in self.nodes if row["nodeKey"] == value]
        return []

    def create_record(self, *args, **options):
        self.sent.append("mutation create")
        if self.group != "admin":
            raise GraphQLRequestError("Not Authorized to access this mutation.")
        return {}

    update_record = create_record


@pytest.fixture(autouse=True)
def amazon_is_unreachable(monkeypatch):
    def refuse(*arguments, **options):
        raise AssertionError("A06 reached AWS")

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


def test_the_flag_that_picks_another_endpoint_is_not_offered():
    for words in ALL_WORDS:
        assert "amplifyOutputs" not in BY_ROUTE[verb_of(words).route].optional


def test_each_verb_declares_editor_except_the_import_of_the_relation_types():
    roles = {words: declaration.least_role for words, declaration in A06.MOVED.items()}
    assert roles.pop(A06.IMPORT_RELATION_TYPES_WORDS) == ADMIN
    assert set(roles.values()) == {EDITOR} and len(roles) == 7


def test_an_editor_renames_a_concept_on_their_token_and_the_answer_names_what_changed():
    answer, site = run(A06.RENAME_WORDS, {"key": "person--ada", "name": "Augusta Ada King", **ACTOR})
    assert answer["exitCode"] == 0 and "update\tSemanticNode\tid-person--ada" in answer["text"] and "apply" in answer["text"]
    assert any("applyKnowledgeReview" in query for query in site.sent)


def test_a_dry_run_rename_sends_no_write():
    answer, site = run(A06.RENAME_WORDS, {"key": "person--ada", "name": "Augusta Ada King", "dryRun": True, **ACTOR})
    assert "dry-run" in answer["text"] and not any("mutation" in query for query in site.sent)


def test_an_editor_adds_and_removes_an_alias():
    added, _ = run(A06.EDIT_ALIASES_WORDS, {"key": "person--ada", "add": "Countess of Lovelace", **ACTOR})
    assert added["exitCode"] == 0 and "update\tSemanticNode" in added["text"]
    with pytest.raises(InvalidArgument, match="--add <name> or --remove <name>"):
        run(A06.EDIT_ALIASES_WORDS, {"key": "person--ada", **ACTOR})


def test_an_editor_links_two_concepts_with_words_for_how_they_relate():
    answer, site = run(A06.LINK_WORDS, {"key": "person--ada", "to": "person--grace", "note": "Both wrote early programs."})
    assert "related_to" in answer["text"] and "created" in answer["text"]
    assert any("createConceptLink" in query for query in site.sent)
    with pytest.raises(InvalidArgument, match="requires --note"):
        run(A06.LINK_WORDS, {"key": "person--ada", "to": "person--grace", "note": " "})
    with pytest.raises(InvalidArgument, match="itself"):
        run(A06.LINK_WORDS, {"key": "person--ada", "to": "person--ada", "note": "same"})


def test_list_duplicates_answers_the_same_pairs_as_text_and_as_json():
    text, _ = run(A06.LIST_DUPLICATES_WORDS, {})
    parsed, _ = run(A06.LIST_DUPLICATES_WORDS, {"json": True})
    assert parsed["json"] == json.loads(parsed["text"]) and isinstance(parsed["json"], list)
    assert text["text"].rstrip().endswith(f"{len(parsed['json'])} pairs")


def test_list_labels_names_a_concept_and_refuses_an_unknown_one():
    answer, _ = run(A06.LIST_LABELS_WORDS, {"concept": "person--grace"})
    assert answer["text"].startswith("Grace Hopper\tperson--grace")
    with pytest.raises(InvalidArgument, match="No concept is named"):
        run(A06.LIST_LABELS_WORDS, {"concept": "nobody"})


def test_write_registry_returns_the_registry_file_in_the_answer():
    answer, _ = run(A06.WRITE_REGISTRY_WORDS, {})
    registry = json.loads(answer["out"])
    assert "person--grace" in {entry["key"] for entry in registry}
    assert "entities" in answer["text"]


def test_name_cluster_refuses_an_unknown_cluster_plainly():
    with pytest.raises(InvalidArgument, match="uid|cluster|proposal"):
        run(A06.NAME_CLUSTER_WORDS, {"uid": "nope", "name": "Elections", **ACTOR})


def test_an_editor_is_refused_the_import_of_relation_types_and_an_admin_runs_it():
    with pytest.raises(ToolForbidden, match="admin group"):
        run(A06.IMPORT_RELATION_TYPES_WORDS, {}, group="editor")
    answer, site = run(A06.IMPORT_RELATION_TYPES_WORDS, {}, group="admin")
    assert answer["exitCode"] == 0 and "relation-types" in answer["text"]


def test_an_agent_importing_relation_types_quotes_whose_instruction_it_followed():
    with pytest.raises(InvalidArgument, match="--on-instruction-of and --quote"):
        run(A06.IMPORT_RELATION_TYPES_WORDS, {}, group="admin", principal=AGENT)
    answer, _ = run(A06.IMPORT_RELATION_TYPES_WORDS, dict(INSTRUCTION), group="admin", principal=AGENT)
    assert answer["exitCode"] == 0


def test_a_site_that_refuses_a_group_is_not_bypassed_by_the_adapter():
    with pytest.raises(GraphQLRequestError):
        FakeSite("editor").graphql("mutation importRelationTypes {}")


def test_the_record_of_who_acted_names_the_person_and_the_agent():
    with audit_captured() as records:
        run(A06.RENAME_WORDS, {"key": "person--ada", "name": "Augusta", **ACTOR}, principal=AGENT)
        run(A06.RENAME_WORDS, {"key": "person--ada", "name": "Augusta", **ACTOR})
    agent, person = records
    assert agent["person"] == "ed@example.test" and agent["actorKind"] == "agent" and agent["agentSubject"] == "agent-1" and agent["role"] == EDITOR
    assert person["actorKind"] == "person" and person["words"] == A06.RENAME_WORDS and person["outcome"] == "done"


def test_the_hosted_tools_refuse_the_flags_that_choose_a_sign_in():
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run(A06.LIST_DUPLICATES_WORDS, {"auth": "iam"})


def test_the_command_line_runs_a_verb_signed_in_and_prints_what_the_function_printed(monkeypatch):
    monkeypatch.setattr(grammar_cli, "_site_for", lambda verb, site: None)
    monkeypatch.setattr(grammar_cli, "_principal", lambda verb, choice, arguments: PERSON)
    monkeypatch.setattr(grammar_cli, "_signed_in_admin", lambda client: False)
    out = io.StringIO()
    code = grammar_cli.run(["knowledge", "concepts", "list-duplicates"], client=FakeSite("editor"), out=out)
    assert code == 0 and out.getvalue().rstrip().endswith("pairs")


def test_the_answer_is_the_same_on_the_command_line_and_the_hosted_tools():
    hosted = run_command(PERSON, verb_of(A06.LIST_DUPLICATES_WORDS), {}, staff=staff_of())
    cli_staff = staff_of()
    cli_staff.through, cli_staff.local_inputs = "cli", {}
    cli = run_command(PERSON, verb_of(A06.LIST_DUPLICATES_WORDS), {}, staff=cli_staff)
    assert hosted["text"] == cli["text"] and hosted["exitCode"] == cli["exitCode"] == 0


def test_the_two_listing_verbs_with_all_stay_in_the_ledger_because_they_need_files_this_item_may_not_touch():
    ledger = json.loads((__import__("pathlib").Path(__file__).parents[1] / "data" / "cli_only" / "A06.json").read_text())
    assert set(ledger["non_local_cli_flags"]) == {"knowledge proposals list", "knowledge relations list"} and "verbs" not in ledger
