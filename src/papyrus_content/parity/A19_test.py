import json

import pytest

from .. import command_registry
from ..command_registry import BY_PATH
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from .audit import audit_captured
from .roles import ADMIN, EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
VERB = BY_PATH[("references", "create-from-catalog")]
LEFT_IN_THE_LEDGER = ("references create-from-catalog-split", "system corpora register-catalog-in-batches", "system corpora enrich-references-in-batches")


class FakeSiteClient:
    endpoint = "https://site.example.test/graphql"
    tenant_id = None

    def __init__(self, name):
        self.name = name
        self.requests = []

    def list_by_index(self, index, value, *args, **kwargs):
        return [{"id": "knowledge-corpus-mom", "role": "canonical", "name": "Mom"}]

    def graphql(self, query, variables):
        request = json.loads(variables["input"])
        self.requests.append(request)
        return {"intakePendingReferences": {"ok": True, "references": [{"id": f"ref-{request['items'][0]['item_id']}", "created": True, "curationStatus": "pending"}]}}


def catalog_of(count):
    return json.dumps({"items": [{"source_uri": f"https://example.com/{number}", "item_id": f"item-{number}", "title": f"Title {number}", "media_type": "text/html",
                                  "ingestion_rationale": "kept"} for number in range(count)]})


def call(client, count=3, principal=EDITOR_PERSON, **arguments):
    return run_command(principal, VERB, {"corpusKey": "mom", "body": catalog_of(count), **arguments}, staff=StaffReads(client=client))


def test_the_verb_is_moved_and_the_three_others_stay_wrapped_and_in_the_ledger():
    from .. import parity_ledger as ledger

    assert not VERB.cli_function and VERB.route == "references:create-from-catalog"
    assert set(ledger.load_ledger_files()["A19"]["verbs"]) == set(LEFT_IN_THE_LEDGER)
    for words in LEFT_IN_THE_LEDGER:
        assert next(verb for verb in command_registry.GRAMMAR if verb.words == words).cli_function
    assert "A19" in command_registry.PARITY.module_names


def test_the_verb_is_declared_for_an_editor_and_offered_on_the_hosted_tools():
    from . import A19

    assert A19.MOVED["references create-from-catalog"].least_role == EDITOR
    assert not command_registry.PARITY.withheld_words(shared_stack=False, tenant=None, single_publication=False) & set(A19.MOVED)


def test_an_editor_files_the_sources_on_their_own_client_one_request_each():
    client = FakeSiteClient("alice")
    answer = call(client)
    assert answer["exitCode"] == 0 and "summary\tcreated=3\talready-existed=0\tnot-confirmed=0" in answer["text"]
    assert [request["items"][0]["item_id"] for request in client.requests] == ["item-0", "item-1", "item-2"]
    assert all(request["corpusId"] == "knowledge-corpus-mom" for request in client.requests)


def test_a_dry_run_writes_nothing():
    client = FakeSiteClient("alice")
    assert "preview only" in call(client, dryRun=True)["text"] and not client.requests


def test_a_catalog_above_the_cap_is_filed_in_slices_with_a_continue_token():
    client = FakeSiteClient("alice")
    first = call(client, count=25)
    assert len(client.requests) == 20 and first["continueToken"] == "20"
    second = call(client, count=25, after=first["continueToken"])
    assert len(client.requests) == 25 and "continueToken" not in second and "next-token" not in second["text"]


def test_an_editor_asking_for_more_than_the_cap_in_one_call_is_refused_with_one_plain_message():
    client = FakeSiteClient("alice")
    with pytest.raises(ToolForbidden, match="at most 20 sources"):
        call(client, count=25, limit=25)
    assert not client.requests


def test_an_admin_is_not_refused_for_asking_for_more_than_the_cap():
    client = FakeSiteClient("alice")
    admin = Principal("staff", "admin@example.test", is_operator=True)
    answer = run_command(admin, VERB, {"corpusKey": "mom", "body": catalog_of(25), "limit": 25}, staff=StaffReads(client=client))
    assert answer["exitCode"] == 0 and len(client.requests) == 20 and answer["continueToken"] == "20"


def test_a_flag_that_needs_a_local_steering_file_or_chooses_a_sign_in_is_refused():
    for name in ("config", "actor", "site"):
        with pytest.raises(InvalidArgument):
            call(FakeSiteClient("alice"), **{name: "x"})


def test_two_callers_file_to_their_own_site_and_never_each_others():
    alice, bob = FakeSiteClient("alice"), FakeSiteClient("bob")
    call(alice, count=1)
    call(bob, count=2)
    assert (len(alice.requests), len(bob.requests)) == (1, 2)


def test_the_audit_record_names_the_person_and_the_agent():
    with audit_captured() as records:
        call(FakeSiteClient("alice"), count=1, principal=EDITOR_AGENT)
    (record,) = records
    assert record["words"] == "references create-from-catalog" and record["outcome"] == "done" and record["writes"] and record["role"] == EDITOR
    assert record["person"] == "ed@example.test" and record["actorKind"] == "agent" and record["agentSubject"] == "agent-1"
