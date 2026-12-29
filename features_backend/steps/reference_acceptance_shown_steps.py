"""Who accepted a Reference, in the command line and MCP output (features_backend/references/reference-acceptance-shown.feature). The backend is a fake."""
from __future__ import annotations

from behave import given, then, when

from papyrus_content import auto_accept
from papyrus_content.catalog import reference_record
from papyrus_content.command_runner import run_command
from papyrus_content.mcp_reference_curation_test import EDITOR, Site, staff as show_staff
from papyrus_content.reference_vote import LINKED_ACTOR, RULE, acceptance_of, is_person_vote
from papyrus_content.story_reference_list_test import reference as listed_reference, site as list_site

AT = "2026-12-05T10:00:00Z"
REASON = "Accepted automatically by the Cyclotron: it was 93.0% sure this is relevant, at or above the bar of 91.0%. An editor can still Reject it."


@given("a Reference the Cyclotron accepted automatically, 93% sure against a bar of 91%")
def step_auto(context):
    context.site = Site(status="accepted")
    context.site.row.update(curationActorKind="cyclotron", curationStatusUpdatedBy="auto:cyclotron", curationStatusUpdatedAt=AT, curationStatusReason=REASON)


@given('a Reference the editor "{label}" accepted')
def step_person(context, label):
    context.site = Site(status="accepted")
    context.site.row.update(curationActorKind="human", curationStatusUpdatedBy=label, curationStatusUpdatedAt=AT, curationStatusReason="Primary source.")


@given("a pending Reference nobody has voted on")
def step_pending(context):
    context.site = Site(status="pending")


@when("an editor shows the Reference on the command line")
def step_show(context):
    context.card = show_staff(context.site).reference_get(EDITOR, lineageId="ref")["reference"]


@then('the acceptance is automatic, by the Cyclotron, recorded by "{label}"')
def step_is_auto(context, label):
    found = context.card["acceptance"]
    assert (found["decider"], found["automaticBy"], found["by"], found["at"]) == ("automatic", "cyclotron", label, AT), found


@then('the acceptance is a person\'s, recorded by "{label}"')
def step_is_person(context, label):
    found = context.card["acceptance"]
    assert (found["decider"], found["by"]) == ("person", label), found


@then("the stored reason names the {confidence} confidence and the {bar} bar")
def step_reason(context, confidence, bar):
    reason = context.card["curationStatusReason"]
    assert f"{confidence} sure" in reason and f"bar of {bar}" in reason, reason


@then("the Reference has no acceptance")
def step_none(context):
    assert context.card["acceptance"] is None


@given("an accepted Reference the Cyclotron accepted automatically, one a person accepted and one still pending")
def step_three(context):
    rows = [listed_reference("auto", "2026-12-03T00:00:00.000Z", curationStatus="accepted", curationActorKind="cyclotron", curationStatusUpdatedBy="auto:cyclotron",
                             curationStatusUpdatedAt=AT, curationStatusReason=REASON),
            listed_reference("person", "2026-12-02T00:00:00.000Z", curationStatus="accepted", curationActorKind="human", curationStatusUpdatedBy="user:ada", curationStatusUpdatedAt=AT),
            listed_reference("waiting", "2026-12-01T00:00:00.000Z")]
    context.staff = list_site({("referencesByNewsroomFeedForList", "references"): rows})


@when("an editor lists the References on the command line")
def step_list(context):
    context.rows = {row["lineageId"]: row for row in run_command(EDITOR, "references list", {}, staff=context.staff)["references"]}


@then("the automatic row says automatic by the Cyclotron and the person's row says person")
def step_rows(context):
    assert (context.rows["auto"]["acceptance"]["decider"], context.rows["auto"]["acceptance"]["automaticBy"]) == ("automatic", "cyclotron")
    assert context.rows["person"]["acceptance"]["decider"] == "person"


@then("the pending row has no acceptance")
def step_pending_row(context):
    assert context.rows["waiting"]["acceptance"] is None


@then("no row carries the long reason")
def step_no_reason(context):
    assert all("curationStatusReason" not in row and "reason" not in (row["acceptance"] or {}) for row in context.rows.values()), context.rows


class Backend:
    def __init__(self):
        self.row = {"id": "ref-v1", "lineageId": "ref", "corpusId": "corpus", "versionState": "current", "curationStatus": "pending", "title": "A source"}

    def get_record(self, model, record_id):
        return dict(self.row)

    def update_record(self, model, payload):
        self.row.update(payload)


def accept_by(path):
    backend = Backend()
    if path == "the Cyclotron's confidence on an unvoted item":
        auto_accept.accept_reference_automatically(backend, backend.row, reason=REASON, evidence={}, now=AT)
    elif path == "a monitor's fixed rule on delivery":
        auto_accept.accept_by_rule(backend, backend.row, monitor_id="hn", rule={"match": "every item"}, now=AT, record_summary=False)
    elif path == "a link to a Story or concept":
        auto_accept.accept_reference_automatically(backend, backend.row, reason="Linked.", evidence={}, now=AT, actor=LINKED_ACTOR, actor_kind=RULE)
    elif path == "a trusted import":
        return reference_record({"item_id": "item-1", "title": "T", "curation_status": "accepted"},
                                {"corpusId": "corpus", "importRunId": "run", "now": AT, "actor": "biblicus-import"})["expected"]
    else:
        raise AssertionError(f"no such path: {path}")
    return backend.row


@when("a Reference is accepted by {path}")
def step_accept(context, path):
    context.accepted = accept_by(path)


@then('it records the actor kind "{kind}" and reads as {decider}')
def step_kind(context, kind, decider):
    row = context.accepted
    assert row["curationStatus"] == "accepted" and row["curationActorKind"] == kind, row
    found = acceptance_of(row)
    said = {"automatic, by the Cyclotron": ("automatic", "cyclotron"), "automatic, by a rule": ("automatic", "rule"), "a catalog acceptance": ("catalog", None)}[decider]
    assert (found["decider"], found.get("automaticBy")) == said, found


@then("it is not counted as an editor's vote")
def step_not_vote(context):
    assert not is_person_vote(context.accepted)
