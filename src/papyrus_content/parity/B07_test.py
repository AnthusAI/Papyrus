import json
import os
from types import SimpleNamespace

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..reference_images import preview_attachment_id
from . import B07
from .audit import audit_captured
from .roles import EDITOR

EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
WORDS = B07.REPAIR_TITLES_WORDS
CORPUS = {"corpusKey": "papers"}


class SiteThatHoldsAddressTitledReferences:
    """A fake site: a feed index of References, their stored preview attachments, and the one mutation ``correctReferenceCapture``."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, references, stored_titles=None):
        self.references = references
        self.stored_titles = stored_titles or {}
        self.mutations = []

    def iterate_newest_first(self, index_name, key_value, **_):
        assert index_name == "referencesByFeedStateAndArrival"
        return iter([row for row in self.references if key_value.endswith("#unrated") and row["curationStatus"] == "pending" or key_value.endswith("#rated") and row["curationStatus"] == "accepted"])

    def get_record(self, model, record_id):
        for reference in self.references:
            if model == "ReferenceAttachment" and record_id == preview_attachment_id(reference) and reference["id"] in self.stored_titles:
                return {"metadata": json.dumps({"title": self.stored_titles[reference["id"]]})}
        return None

    def graphql(self, query, variables=None):
        assert "correctReferenceCapture(" in query, query
        self.mutations.append(json.loads(variables["input"]))
        return {"correctReferenceCapture": json.dumps({"ok": True, "changed": True})}


def reference(number, status="pending"):
    return {"id": f"ref-{number}", "curationStatus": status, "title": f"https://example.test/{number}", "sourceUri": f"https://example.test/{number}"}


@pytest.fixture(autouse=True)
def poisoned_aws_and_no_page_reads(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    monkeypatch.setattr(B07, "explore_one_public_page", lambda address, **_: SimpleNamespace(ok=True, failure=None, metadata=SimpleNamespace(title=f"Title of {address}", site_name=None)))


def run(principal, fake_site, *, through=None, **arguments):
    staff = StaffReads(fake_site)
    staff.site_admin = False
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    return run_command(principal, WORDS, {"corpusKey": "papers", **arguments}, staff=staff)


def test_the_verb_is_declared_for_editors_and_site_is_not_a_flag_any_more():
    assert B07.MOVED[WORDS].least_role == EDITOR
    command = BY_ROUTE[BY_PATH[tuple(WORDS.split())].route]
    assert "site" not in command.optional and {"write", "fetch", "limit", "pace", "status", "corpusKey"} <= set(command.optional)


def test_both_surfaces_answer_the_same_and_the_preview_writes_nothing():
    answers = []
    for through in ("cli", None):
        site = SiteThatHoldsAddressTitledReferences([reference(1)], {"ref-1": "A stored title"})
        answers.append(run(EDITOR_PERSON, site, through=through))
        assert site.mutations == []
    assert answers[0] == answers[1] and "would_set" in answers[0]["text"] and answers[0]["exitCode"] == 0


def test_a_write_records_the_stored_title_as_the_callers_own_request_and_the_record_names_the_person():
    site = SiteThatHoldsAddressTitledReferences([reference(1)], {"ref-1": "A stored title"})
    with audit_captured() as records:
        answer = run(EDITOR_AGENT, site, write=True)
    assert site.mutations == [{"referenceId": "ref-1", "pageTitle": "A stored title"}] and "set 1" in answer["text"]
    assert (records[0]["person"], records[0]["agentSubject"], records[0]["outcome"]) == ("ed@example.test", "agent-1", "done")


def test_fetch_reads_the_page_only_through_the_safe_fetch_and_only_with_write():
    site = SiteThatHoldsAddressTitledReferences([reference(1)])
    answer = run(EDITOR_PERSON, site, write=True, fetch=True, pace=0)
    assert site.mutations == [{"referenceId": "ref-1", "pageTitle": "Title of https://example.test/1"}] and "set 1" in answer["text"]
    refused = run(EDITOR_PERSON, SiteThatHoldsAddressTitledReferences([reference(1)]), fetch=True, through="cli")
    assert refused["exitCode"] == 2


def test_a_hosted_call_is_bounded_and_the_command_line_is_not():
    many = [reference(number) for number in range(1, 61)]
    stored = {row["id"]: "T" for row in many}
    hosted = SiteThatHoldsAddressTitledReferences(many, stored)
    run(EDITOR_PERSON, hosted, write=True)
    assert len(hosted.mutations) == B07.LONGEST_HOSTED_BATCH_FROM_STORED_TITLES
    line = SiteThatHoldsAddressTitledReferences(many, stored)
    run(EDITOR_PERSON, line, write=True, through="cli")
    assert len(line.mutations) == 60
    with pytest.raises(InvalidArgument, match="at most 10"):
        run(EDITOR_PERSON, SiteThatHoldsAddressTitledReferences(many), write=True, fetch=True, limit=11)


def test_a_hosted_call_cannot_choose_a_site_or_a_sign_in():
    with pytest.raises(InvalidArgument):
        run(EDITOR_PERSON, SiteThatHoldsAddressTitledReferences([]), site="other.example.test")
    with pytest.raises(InvalidArgument):
        run(EDITOR_PERSON, SiteThatHoldsAddressTitledReferences([]), auth="iam")


def test_the_choice_of_lane_is_left_as_it_was_found():
    os.environ["PAPYRUS_GRAPHQL_AUTH"] = "iam"
    try:
        run(EDITOR_PERSON, SiteThatHoldsAddressTitledReferences([reference(1)], {"ref-1": "T"}), through="cli")
        assert os.environ["PAPYRUS_GRAPHQL_AUTH"] == "iam"
    finally:
        del os.environ["PAPYRUS_GRAPHQL_AUTH"]


def test_a_site_that_refuses_the_editor_is_one_plain_refusal():
    class Refusing(SiteThatHoldsAddressTitledReferences):
        def graphql(self, query, variables=None):
            from ..operator_errors import GraphQLRequestError

            raise GraphQLRequestError("Not Authorized", status_code=403)

    answer = run(EDITOR_PERSON, Refusing([reference(1)], {"ref-1": "T"}), write=True)
    assert answer["exitCode"] == 2 and "does not have that access" in answer["errorText"]


def test_the_three_other_verbs_stay_in_the_ledger_with_their_reasons():
    ledger = json.load(open(os.path.join(os.path.dirname(__file__), "..", "data", "cli_only", "B07.json")))["verbs"]
    assert set(ledger) == {"references capture-thumbnails", "references enrich-images", "reviews mark-submission-handled"}
    assert all(len(entry["reason"]) > 80 for entry in ledger.values())
