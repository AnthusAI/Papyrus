"""``referenceNeighbours``: the site's function answers the section agent's and the vote's neighbour questions from the index it holds (PPY-f41e27)."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for entry in (ROOT / "src",):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.reference_neighbours_test import Index, Rows, accepted  # noqa: E402

spec = importlib.util.spec_from_file_location("content_actions_handler_neighbours", Path(__file__).with_name("handler.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def site(monkeypatch, sections):
    vectors, rows, status = {"target": [1.0, 0.0]}, [accepted("target")], {"target": "accepted"}
    for number, section in enumerate(sections):
        vectors[f"n{number}"], status[f"n{number}"] = [1.0, 0.02 * (number + 1)], "accepted"
        rows.append(accepted(f"n{number}", section))
    index, client = Index(vectors, status), Rows(rows)
    monkeypatch.setenv("PAPYRUS_S3_VECTOR_INDEX_ARN", "arn:aws:s3vectors:us-east-1:123456789012:bucket/b/index/i")
    monkeypatch.setattr("papyrus_knowledge_query.services.S3VectorsProvider", lambda **_kwargs: index)
    monkeypatch.setattr(module, "authoring_client", lambda: client)
    return index


def test_a_section_question_answers_with_the_evidence_of_the_closest_editor_filed_references(monkeypatch):
    site(monkeypatch, ["alpha#security"] * 10)
    answer = module.reference_neighbours_action({"kind": "section", "referenceId": "target"})
    assert answer["ok"] and answer["evidence"]["majority"] == {"sectionId": "alpha#security", "share": 1.0, "count": 10}


def test_a_vote_question_answers_with_the_numbers_the_vote_records(monkeypatch):
    site(monkeypatch, ["alpha#security"] * 3)
    answer = module.reference_neighbours_action({"kind": "vote", "lineageId": "target", "corpusId": "corpus"})
    assert answer["ok"] and answer["numbers"]["available"] and answer["numbers"]["maxSimilarityAccepted"] > 0.99


def test_the_vote_functions_own_direct_call_and_the_graphql_field_reach_the_same_action(monkeypatch):
    site(monkeypatch, ["alpha#security"] * 3)
    direct = module._handle({"referenceNeighbours": {"kind": "vote", "lineageId": "target", "corpusId": "corpus"}})
    assert direct["ok"] and direct["numbers"]["schema"] == "reference-vote-neighbours/v1"


def test_a_site_without_the_index_says_so_and_a_missing_reference_is_not_found(monkeypatch):
    monkeypatch.delenv("PAPYRUS_S3_VECTOR_INDEX_ARN", raising=False)
    assert module.reference_neighbours_action({"kind": "section", "referenceId": "target"})["errors"][0]["code"] == "knowledge-index-not-configured"
    site(monkeypatch, [])
    assert module.reference_neighbours_action({"kind": "section", "referenceId": "nobody"})["errors"][0]["code"] == "reference-not-found"
    with pytest.raises(module.PublishError):
        module.reference_neighbours_action({"kind": "other"})


def field_event(identity):
    return {"fieldName": "referenceNeighbours", "identity": identity, "arguments": {"input": '{"kind": "section", "referenceId": "target"}'}}


IDENTITY_POOL_ACCOUNT_WITHOUT_GROUP = {
    "accountId": "123456789012",
    "userArn": "arn:aws:sts::123456789012:assumed-role/amplify-auth-role/CognitoIdentityCredentials",
    "cognitoIdentityId": "us-east-1:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    "cognitoIdentityPoolId": "us-east-1:pool",
    "cognitoIdentityAuthType": "authenticated",
}


def test_a_signed_in_account_without_a_group_is_refused_through_the_identity_pool(monkeypatch):
    site(monkeypatch, ["a"] * 10)
    with pytest.raises(PermissionError):
        module._handle_field(field_event(IDENTITY_POOL_ACCOUNT_WITHOUT_GROUP))


@pytest.mark.parametrize("identity", [
    {"sub": "editor-sub", "claims": {"cognito:groups": ["editor"]}},
    {"accountId": "123456789012", "userArn": "arn:aws:sts::123456789012:assumed-role/section-runner/function"},
], ids=["an editor's session (the CLI signed in, the hosted tools, the console)", "an operator or worker on its own IAM role"])
def test_an_editor_and_an_operator_role_are_still_answered(monkeypatch, identity):
    site(monkeypatch, ["a"] * 10)
    answer = module._handle_field(field_event(identity))
    assert answer["ok"] is True
