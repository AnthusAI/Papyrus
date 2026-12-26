import json
import sys
import types

import pytest

from ..command_registry import BY_PATH, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from .A04 import HANDLERS, LEAST_ROLE_OF_VERB, MOVED, VERBS
from .audit import audit_captured
from .roles import ADMIN, EDITOR

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "go ahead"}
VERBS_STILL_IN_THE_LEDGER = {"references merge-duplicate-identifiers"}


class FakeSite:
    def __init__(self, name="alice"):
        self.name = name
        self.tenant_id = None
        self.mutations = []

    def list_records(self, model):
        return {"Reference": [{"id": "r1", "title": "One", "sourceUrl": "https://example.test/a", "curationStatus": "accepted"},
                              {"id": "r2", "title": "One", "sourceUrl": "https://example.test/a", "curationStatus": "pending"}]}.get(model, [])

    def list_by_index(self, *arguments, **keywords):
        return []

    def iterate_newest_first(self, *arguments, **keywords):
        return iter(())

    def graphql(self, query, variables):
        self.mutations.append(variables)
        return {"reviewReferenceCuration": {"ok": True, "action": variables["action"], "referenceId": variables["referenceId"], "status": "accepted", "reasonCode": None}}


@pytest.fixture
def staff_class(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", None)
    monkeypatch.setitem(sys.modules, "botocore", None)

    class ThisStaff(StaffReads):
        available_commands = frozenset(LEAST_ROLE_OF_VERB)
        merged = PARITY

    return ThisStaff


def staff_for(staff_class, *, admin, through="hosted"):
    staff = staff_class(client=FakeSite())
    staff.site_admin = admin
    staff.through = through
    return staff


def verb_of(staff_class, words):
    return next(verb for verb in staff_class.merged.grammar if verb.words == words)


def test_the_module_moves_eight_verbs_and_leaves_merge_duplicate_identifiers_in_the_ledger():
    assert {verb.words for verb in VERBS} == set(LEAST_ROLE_OF_VERB) and len(HANDLERS) == 8
    assert "references merge-duplicate-identifiers" not in MOVED
    assert BY_PATH[("references", "merge-duplicate-identifiers")].cli_function


def test_each_verb_declares_the_least_role_the_site_already_gives():
    assert {words: declaration.least_role for words, declaration in MOVED.items()} == LEAST_ROLE_OF_VERB
    assert {words for words, role in LEAST_ROLE_OF_VERB.items() if role == ADMIN} == {
        "references review-classification", "references retire-junk-suggestions", "references queue-predictions", "references queue-enrichment"}


def test_an_editor_reads_duplicates_and_the_answer_is_the_same_from_the_command_line_and_the_hosted_tools(staff_class):
    verb = verb_of(staff_class, "references list-duplicates")
    hosted = run_command(PERSON, verb, {"format": "json", "skipTextHashes": True}, staff=staff_for(staff_class, admin=False))
    command_line = run_command(PERSON, verb, {"format": "json", "skipTextHashes": True}, staff=staff_for(staff_class, admin=False, through="cli"))
    assert hosted["exitCode"] == 0 and json.loads(hosted["text"])["references"] == 2
    assert hosted["text"] == command_line["text"]


@pytest.mark.parametrize("words, arguments", [
    ("references retire-junk-suggestions", {}),
    ("references queue-predictions", {"corpusKey": "main", "dryRun": True}),
    ("references queue-enrichment", {"corpusKey": "main", "dryRun": True}),
])
def test_the_admin_verbs_refuse_an_editor_with_one_plain_message(staff_class, words, arguments):
    with audit_captured() as records:
        with pytest.raises(ToolForbidden, match="admin group"):
            run_command(PERSON, verb_of(staff_class, words), arguments, staff=staff_for(staff_class, admin=False))
    assert records[-1]["outcome"] == "refused" and records[-1]["person"] == "ed@example.test"


@pytest.mark.parametrize("words, arguments", [
    ("references retire-junk-suggestions", {}),
    ("references queue-predictions", {"corpusKey": "main", "dryRun": True}),
    ("references queue-enrichment", {"corpusKey": "main", "dryRun": True}),
])
def test_an_admin_runs_the_admin_verbs_and_an_agent_must_quote_whose_instruction_it_followed(staff_class, words, arguments):
    verb = verb_of(staff_class, words)
    admin = staff_for(staff_class, admin=True)
    assert run_command(PERSON, verb, arguments, staff=admin)["exitCode"] == 0
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run_command(AGENT, verb, arguments, staff=staff_for(staff_class, admin=True))
    with audit_captured() as records:
        run_command(AGENT, verb, {**arguments, **INSTRUCTION}, staff=staff_for(staff_class, admin=True))
    assert records[-1]["actorKind"] == "agent" and records[-1]["person"] == "ed@example.test" and records[-1]["onInstructionOf"] == "Ada"


def test_a_review_of_curation_runs_through_the_signed_in_mutation_so_the_vote_names_the_person(staff_class):
    staff = staff_for(staff_class, admin=False)
    answer = run_command(PERSON, verb_of(staff_class, "references review-curation"), {"reference": "r1", "action": "accept", "note": "good"}, staff=staff)
    assert answer["text"] == "references\treview-curation\tr1\taccept\taccepted\t\n"
    assert staff.client.mutations == [{"referenceId": "r1", "action": "accept", "note": "good", "reasonCode": None, "sectionId": None, "agentLabel": None}]


def test_listing_predictions_works_for_an_editor_and_refuses_a_local_steering_flag_on_the_hosted_tools(staff_class):
    verb = verb_of(staff_class, "references list-predictions")
    assert run_command(PERSON, verb, {"limit": 5}, staff=staff_for(staff_class, admin=False))["exitCode"] == 0
    with pytest.raises(InvalidArgument, match="not available on the hosted tools") as refused:
        run_command(PERSON, verb, {"corpusKey": "main"}, staff=staff_for(staff_class, admin=False))
    assert refused.value.field == "corpusKey"


def test_the_relevance_audit_is_offered_to_editors_and_the_classification_review_to_admins_only(staff_class):
    audit = run_command(PERSON, verb_of(staff_class, "references audit-relevance"), {"json": True}, staff=staff_for(staff_class, admin=False))
    assert audit["exitCode"] == 0 and "json" in audit
    verb = verb_of(staff_class, "references review-classification")
    with audit_captured() as records, pytest.raises(ToolForbidden, match="admin group"):
        run_command(PERSON, verb, {"relation": "x", "action": "reject"}, staff=staff_for(staff_class, admin=False))
    assert records[-1]["outcome"] == "refused"
    with pytest.raises(InvalidArgument, match="action"):
        run_command(PERSON, verb, {"relation": "x", "action": "defer"}, staff=staff_for(staff_class, admin=True))


def test_a_flag_that_chooses_a_backend_is_not_accepted_by_a_verb_that_does_not_declare_it(staff_class):
    with pytest.raises(InvalidArgument, match="Unknown argument"):
        run_command(PERSON, verb_of(staff_class, "references list-duplicates"), {"backend": "cloud"}, staff=staff_for(staff_class, admin=False))
