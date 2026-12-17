"""Who accepted a Reference, as every output says it (PPY-35ae45): automatic or a person's, from the recorded actor kind, on every path that accepts."""
from __future__ import annotations

import pytest

from . import auto_accept
from .catalog import reference_record
from .command_runner import run_command
from .mcp_reference_curation_test import EDITOR, Site, staff as show_staff
from .reference_vote import AGENT, CATALOG, CYCLOTRON, HUMAN, RULE, acceptance_of, latest_vote, vote_standing
from .story_reference_list_test import reference as listed_reference, site as list_site

ACCEPTED = {"curationStatus": "accepted", "curationStatusUpdatedAt": "2026-12-05T10:00:00Z"}


@pytest.mark.parametrize("fields,decider,extra", [
    ({"curationActorKind": CYCLOTRON, "curationStatusUpdatedBy": "auto:cyclotron"}, "automatic", {"automaticBy": "cyclotron"}),
    ({"curationActorKind": RULE, "curationStatusUpdatedBy": "auto:rule"}, "automatic", {"automaticBy": "rule"}),
    ({"curationActorKind": RULE, "curationStatusUpdatedBy": "auto:linked"}, "automatic", {"automaticBy": "rule"}),
    ({"curationStatusUpdatedBy": "auto:cyclotron"}, "automatic", {"automaticBy": "cyclotron"}),   # a row written before the kind was recorded, by the router's own label
    ({"curationStatusUpdatedBy": "auto:rule"}, "automatic", {"automaticBy": "rule"}),
    ({"curationActorKind": HUMAN, "curationStatusUpdatedBy": "user:ada"}, "person", {"viaAgent": False, "onInstructionOf": None}),
    ({"curationActorKind": AGENT, "curationStatusUpdatedBy": "agent:claude", "curationDelegation": '{"onInstructionOf": "Ada", "instruction": "Accept it."}'}, "person",
     {"viaAgent": True, "onInstructionOf": "Ada"}),
    ({"curationActorKind": AGENT, "curationStatusUpdatedBy": "agent:claude"}, "agent", {}),
    ({"curationActorKind": CATALOG, "curationStatusUpdatedBy": "biblicus-import"}, "catalog", {}),
    ({"curationStatusUpdatedBy": "someone@example.test"}, "unrecorded", {}),   # a name is never read as a kind
    ({"curationActorKind": "robot", "curationStatusUpdatedBy": "auto:cyclotron"}, "unrecorded", {}),
])
def test_the_decider_of_an_acceptance_comes_from_the_recorded_kind(fields, decider, extra):
    found = acceptance_of({**ACCEPTED, **fields})
    assert found["decider"] == decider and {key: found[key] for key in extra} == extra
    assert found["by"] == fields.get("curationStatusUpdatedBy") and found["at"] == "2026-12-05T10:00:00Z"


def test_a_reference_that_does_not_stand_accepted_has_no_acceptance():
    assert acceptance_of({"curationStatus": "pending", "curationActorKind": CYCLOTRON}) is None
    assert acceptance_of({"curationStatus": "rejected", "curationActorKind": HUMAN}) is None
    assert acceptance_of(None) is None


class Backend:
    """A one-Reference backend for the router's own writes."""

    def __init__(self):
        self.row = {"id": "ref-v1", "lineageId": "ref", "corpusId": "corpus", "versionState": "current", "curationStatus": "pending", "title": "A source"}

    def get_record(self, model, record_id):
        return dict(self.row)

    def update_record(self, model, payload):
        self.row.update(payload)


def test_the_cyclotrons_acceptance_records_the_cyclotron_kind_and_reads_as_automatic():
    backend = Backend()
    assert auto_accept.accept_reference_automatically(backend, backend.row, reason="93% sure", evidence={}, now="2026-12-05T10:00:00Z")
    assert (backend.row["curationActorKind"], backend.row["curationStatusUpdatedBy"]) == (CYCLOTRON, "auto:cyclotron")
    assert acceptance_of(backend.row)["automaticBy"] == "cyclotron" and vote_standing(backend.row) == "machine"


def test_a_monitor_rules_acceptance_records_the_rule_kind_and_reads_as_automatic():
    backend = Backend()
    assert auto_accept.accept_by_rule(backend, backend.row, monitor_id="hn", rule={"match": "every item"}, now="2026-12-05T10:00:00Z", record_summary=False)
    assert (backend.row["curationActorKind"], backend.row["curationStatusUpdatedBy"]) == (RULE, "auto:rule")
    assert acceptance_of(backend.row)["automaticBy"] == "rule"


def test_a_link_makes_the_rule_kind_and_a_trusted_import_makes_the_catalog_kind():
    backend = Backend()
    assert auto_accept.accept_reference_automatically(backend, backend.row, reason="linked", evidence={}, now="2026-12-05T10:00:00Z", actor=auto_accept.LINKED_ACTOR, actor_kind=RULE)
    assert acceptance_of(backend.row)["decider"] == "automatic"
    imported = reference_record({"item_id": "item-1", "title": "T", "curation_status": "accepted"},
                                {"corpusId": "corpus", "importRunId": "run", "now": "2026-12-05T10:00:00Z", "actor": "biblicus-import"})["expected"]
    assert imported["curationStatus"] == "accepted" and imported["curationActorKind"] == CATALOG and vote_standing(imported) == "machine"
    assert acceptance_of(imported)["decider"] == "catalog"
    pending = reference_record({"item_id": "item-2", "title": "T", "curation_status": "pending", "ingestion_rationale": "found it"},
                               {"corpusId": "corpus", "importRunId": "run", "now": "2026-12-05T10:00:00Z", "actor": "biblicus-import"})["expected"]
    assert not pending.get("curationActorKind"), "no vote, no kind"


def test_references_show_says_who_accepted_it_and_why():
    site = Site(status="accepted")
    site.row.update(curationActorKind=CYCLOTRON, curationStatusUpdatedBy="auto:cyclotron", curationStatusUpdatedAt="2026-12-05T10:00:00Z",
                    curationStatusReason="Accepted automatically by the Cyclotron: it was 93.0% sure this is relevant, at or above the bar of 91.0%.")
    card = show_staff(site).reference_get(EDITOR, lineageId="ref")["reference"]
    assert card["acceptance"] == {"decider": "automatic", "automaticBy": "cyclotron", "actorKind": CYCLOTRON, "by": "auto:cyclotron", "at": "2026-12-05T10:00:00Z"}
    assert "93.0% sure" in card["curationStatusReason"] and card["curationActorKind"] == CYCLOTRON
    site.row.update(curationActorKind=HUMAN, curationStatusUpdatedBy="user:ada", curationStatusReason="Primary source.")
    assert show_staff(site).reference_get(EDITOR, lineageId="ref")["reference"]["acceptance"]["decider"] == "person"
    pending = Site(status="pending")
    assert show_staff(pending).reference_get(EDITOR, lineageId="ref")["reference"]["acceptance"] is None


def test_references_list_marks_each_row_automatic_or_a_persons_and_leaves_the_long_reason_to_show():
    rows = [listed_reference("auto", "2026-12-03T00:00:00.000Z", curationStatus="accepted", curationActorKind=CYCLOTRON, curationStatusUpdatedBy="auto:cyclotron",
                             curationStatusUpdatedAt="2026-12-03T01:00:00Z"),
            listed_reference("person", "2026-12-02T00:00:00.000Z", curationStatus="accepted", curationActorKind=HUMAN, curationStatusUpdatedBy="user:ada"),
            listed_reference("waiting", "2026-12-01T00:00:00.000Z")]
    staff = list_site({("referencesByCurationStatusKeyForList", "knowledge-corpus-x#accepted"): rows[:2], ("referencesByNewsroomFeedForList", "references"): rows})
    listed = {row["lineageId"]: row for row in run_command(EDITOR, "references list", {}, staff=staff)["references"]}
    assert listed["auto"]["acceptance"] == {"decider": "automatic", "automaticBy": "cyclotron", "by": "auto:cyclotron", "at": "2026-12-03T01:00:00Z"}
    assert listed["person"]["acceptance"]["decider"] == "person" and listed["waiting"]["acceptance"] is None


@pytest.mark.parametrize("stored,expected", [
    (None, None),
    ('{"schema":"reference-vote-neighbours/v1","available":true,"knnAcceptedShare":0.5}',
     {"schema": "reference-vote-neighbours/v1", "available": True, "knnAcceptedShare": 0.5}),
    ('{"available":false,"reason":"No vector index"}', {"available": False, "reason": "No vector index"}),
])
def test_only_reference_show_reports_the_existing_neighbour_payload(stored, expected):
    site = Site(status="rejected")
    site.row.update(curationActorKind=HUMAN, curationNeighbours=stored)
    staff = show_staff(site)
    assert run_command(EDITOR, "references show", {"lineageId": "ref"}, staff=staff)["reference"]["neighbours"] == expected
    assert "neighbours" not in staff._reference_get(EDITOR, lineageId="ref")["reference"]
    assert site.sent == []


def test_reference_show_falls_back_on_an_older_schema_but_not_an_authorization_error():
    from .operator_errors import GraphQLRequestError

    class OlderSite(Site):
        refusal = "FieldUndefined: Field 'curationNeighbours' in type 'Reference'"

        def graphql(self, query, variables=None):
            if "curationNeighbours" in query:
                raise GraphQLRequestError(self.refusal)
            return super().graphql(query, variables)

    site = OlderSite()
    assert show_staff(site).reference_get(EDITOR, lineageId="ref")["reference"]["neighbours"] is None
    for refusal in (
        "Not authorized to access curationNeighbours",
        "FieldUndefined: Field 'curationNeighbours' in type 'Reference'; Not authorized",
        "FieldUndefined: Field 'starRating' in type 'Reference' (curationNeighbours selected too)",
        "FieldUndefined: Field 'curationNeighbours' in type 'OtherType'",
    ):
        site.refusal = refusal
        with pytest.raises(GraphQLRequestError) as error:
            show_staff(site).reference_get(EDITOR, lineageId="ref")
        assert str(error.value) == refusal


def test_reference_show_does_not_expose_neighbours_to_readers_or_other_tenants():
    from .command_runner import Principal, StaffReads, ToolForbidden

    site = Site(status="rejected")
    site.row.update(tenantId="other", curationActorKind=HUMAN, curationNeighbours='{"available":true}')
    for principal in (Principal("reader", "reader", "reader"), Principal("public", "public")):
        with pytest.raises(ToolForbidden):
            run_command(principal, "references show", {"lineageId": "ref"}, staff=show_staff(site))

    site.tenant_id = "this-site"
    with pytest.raises(ToolForbidden):
        run_command(EDITOR, "references show", {"lineageId": "ref"}, staff=StaffReads(site, single_publication=True))


def test_reference_list_omits_recorded_neighbours():
    row = listed_reference("one", "2026-12-03T00:00:00.000Z", curationNeighbours='{"available":true}')
    staff = list_site({("referencesByNewsroomFeedForList", "references"): [row]})
    [entry] = run_command(EDITOR, "references list", {}, staff=staff)["references"]
    assert "neighbours" not in entry and "curationNeighbours" not in entry
