"""Steps for features_backend/references/parity-a19.feature: the moved catalog filing with a fake site client. No network, login or AWS."""
import json

from behave import given, then, when

from papyrus_content import parity_ledger
from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_runner import Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.parity.audit import audit_captured

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
WORDS = ("references", "create-from-catalog")


class FakeSiteClient:
    endpoint = "https://site.example.test/graphql"
    tenant_id = None

    def __init__(self):
        self.requests = []

    def list_by_index(self, index, value, *args, **kwargs):
        return [{"id": "knowledge-corpus-mom", "role": "canonical", "name": "Mom"}]

    def graphql(self, query, variables):
        request = json.loads(variables["input"])
        self.requests.append(request)
        return {"intakePendingReferences": {"ok": True, "references": [{"id": f"ref-{request['items'][0]['item_id']}", "created": True, "curationStatus": "pending"}]}}


def _catalog(count):
    return json.dumps({"items": [{"source_uri": f"https://example.com/{number}", "item_id": f"item-{number}", "title": f"Title {number}", "media_type": "text/html",
                                  "ingestion_rationale": "kept"} for number in range(count)]})


def _file(context, principal, **extra):
    return run_command(principal, BY_PATH[WORDS], {"corpusKey": "mom", "body": context.catalog, **extra}, staff=StaffReads(client=context.client))


@given("an A19 site and a catalog of {count:d} sources")
def step_site_and_catalog(context, count):
    context.client = FakeSiteClient()
    context.catalog = _catalog(count)


@when("the A19 editor files the catalog through the tool")
def step_editor_files(context):
    context.answer = _file(context, PERSON)


@when("the A19 editor asks for {count:d} sources in one call")
def step_editor_asks_for_more(context, count):
    try:
        _file(context, PERSON, limit=count)
    except ToolForbidden as refused:
        context.refusal = str(refused)


@when("an A19 agent working for a person files the catalog through the tool")
def step_agent_files(context):
    with audit_captured() as records:
        _file(context, AGENT)
    context.records = records


@then("the A19 site holds {count:d} intake requests and the answer reports {created:d} created")
def step_requests_and_created(context, count, created):
    assert len(context.client.requests) == count and f"created={created}" in context.answer["text"]


@then('the A19 site holds {count:d} intake requests and the answer gives the continue token "{token}"')
def step_requests_and_token(context, count, token):
    assert len(context.client.requests) == count and context.answer["continueToken"] == token


@then("the A19 call is refused with a plain message and nothing is filed")
def step_refused(context):
    assert "at most 20 sources" in context.refusal and not context.client.requests


@then("the A19 audit record names the person and the agent")
def step_audit(context):
    (record,) = context.records
    assert record["person"] == "ed@example.test" and record["agentSubject"] == "agent-1" and record["actorKind"] == "agent" and record["outcome"] == "done"


@then("the A19 ledger holds exactly the three verbs that were not moved")
def step_ledger(context):
    assert set(parity_ledger.load_ledger_files()["A19"]["verbs"]) == {
        "references create-from-catalog-split", "system corpora register-catalog-in-batches", "system corpora enrich-references-in-batches"}
