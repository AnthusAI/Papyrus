from __future__ import annotations

import json
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import Mock, patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import boto3
from behave import given, then, when
from moto import mock_aws

from papyrus_content.announcements.actions import PAID_SEARCH, RUN_HISTORY, handle_event
from papyrus_content.announcements.opportunity_runs import RunStore
from papyrus_content.announcements.opportunity_search import NoRedirects
from papyrus_content.announcements.spend import SpendLedger
from papyrus_content.appsync_event import amplify_function_event, user_pool_identity
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE, TENANT_ID_ENVIRONMENT_VARIABLE

QUERY = "independent audit"
TOKEN = "test-token-not-for-the-response"
REQUEST_ID = str(UUID(int=1))
OTHER_REQUEST_ID = str(UUID(int=2))
PERSON_ENV = {TENANT_ID_ENVIRONMENT_VARIABLE: "alpha", TENANCY_MODE_ENVIRONMENT_VARIABLE: "dedicated"}
RESPONSE = {"data": [
    {"id": "100", "conversation_id": "100", "author_id": "1", "text": "Can we get an independent audit?"},
    {"id": "200", "author_id": "2", "text": "protected content"},
    {"id": "300", "author_id": "3", "text": "visibility is not known"},
    {"id": "400", "author_id": "4", "text": "withheld post", "withheld": {"country_codes": ["XX"]}},
], "includes": {"users": [{"id": "1", "protected": False, "description": "not needed"},
                          {"id": "2", "protected": True},
                          {"id": "4", "protected": False}]}, "meta": {"next_token": "never returned"}}


def identity(role="editor", tenant="alpha", client="human-console"):
    value = user_pool_identity("tester", [role])
    value["claims"].update({"client_id": client, f"papyrus_tenant_{role}": tenant})
    return value


def call(context, who, payload=None, operation=PAID_SEARCH):
    body = {"query": QUERY, "maxResults": 10} if payload is None else payload
    if operation == PAID_SEARCH and "requestId" not in body and "noRequestId" not in body:   # every caller sends a request id; a test of one that does not says so
        body = {**body, "requestId": str(uuid4())}
    body = {key: value for key, value in body.items() if key != "noRequestId"}
    return handle_event(amplify_function_event("Query" if operation == RUN_HISTORY else "Mutation", operation, {"input": json.dumps(body)}, who),
                        context.opp_accounts, context.opp_settings, context.opp_ledger, account_id="123456789012",
                        run_store=getattr(context, "opportunity_run_store_factory", None), reference_lookup=getattr(context, "opp_reference_lookup", None))


@given("a dedicated site has an existing connected X account and a search cap for one page")
def site_ready(context):
    stack = ExitStack()
    context.add_cleanup(stack.close)
    stack.enter_context(patch.dict("os.environ", PERSON_ENV))
    stack.enter_context(mock_aws())
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="opportunities-ledger", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}],
    )
    context.opp_ledger = Mock(return_value=SpendLedger(table, "alpha"))
    context.opp_table = table
    context.opp_accounts = Mock()
    context.opp_accounts.status.return_value = {"connection": "connected", "accountId": "5", "scopes": ["tweet.read", "users.read", "tweet.write"]}
    context.opp_accounts.access_token.return_value = TOKEN
    context.opp_settings = Mock()
    context.opp_settings.read.return_value = {"mode": "off", "billingCycleDay": 1, "opportunities": {
        "enabled": True, "budget": "0.15", "postPrice": "0.005", "userPrice": "0.010",
    }}
    context.opp_opener = stack.enter_context(patch("papyrus_content.announcements.opportunity_search.build_opener"))
    context.opp_open = context.opp_opener.return_value.open
    context.opp_open.side_effect = lambda *_a, **_kw: BytesIO(json.dumps(RESPONSE).encode())


@when("a signed-in editor requests opportunities")
def request_once(context):
    context.opp_answer = call(context, identity())


@then("only a public author's post and an estimated-cost receipt are returned")
def public_capture(context):
    answer = context.opp_answer
    assert answer["ok"], answer
    assert answer["capture"][QUERY]["data"] == [{"id": "100", "conversation_id": "100", "text": "Can we get an independent audit?"}]
    assert answer["capture"][QUERY]["meta"] == {"result_count": 1, "more_available": True}
    assert answer["receipt"] == {"postsReturnedByX": 4, "usersReturnedByX": 3, "publicPosts": 1,
                                 "reservedUsd": "0.150", "reservedThisCycleUsd": "0.15", "estimatedUsd": "0.050"}
    assert all(item not in json.dumps(answer) for item in (TOKEN, "protected content", "not needed", "never returned"))


@then("X receives one fixed GET search without a second page")
def x_read_only(context):
    context.opp_accounts.access_token.assert_called_once_with(expected_account_id="5")
    context.opp_open.assert_called_once()
    assert isinstance(context.opp_opener.call_args.args[0], NoRedirects)
    request = context.opp_open.call_args.args[0]
    url = urlsplit(request.full_url)
    assert request.get_method() == "GET"
    assert (url.scheme, url.netloc, url.path) == ("https", "api.x.com", "/2/tweets/search/recent")
    assert parse_qs(url.query)["max_results"] == ["10"]
    assert parse_qs(url.query)["expansions"] == ["author_id"]
    assert request.get_header("Authorization") == f"Bearer {TOKEN}"
    rows = [row for row in context.opp_table.scan()["Items"] if row["pk"].startswith("SPEND#")]
    assert len(rows) == 1 and rows[0]["pk"].startswith("SPEND#alpha#x:5:opportunities#")
    assert int(rows[0]["microUsd"]) == 150000


@when("a reader, an IAM role, and a foreign editor try to search")
def request_denied(context):
    iam = {"accountId": "123456789012", "userArn": "arn:aws:iam::123456789012:role/operator"}
    context.opp_denials = [call(context, who) for who in (identity(role="member"), iam, identity(tenant="beta"))]
    context.opp_denials.append(call(context, identity(), {"query": QUERY, "maxResults": 10, "tenantId": "beta"}))
    with patch.dict("os.environ", {TENANCY_MODE_ENVIRONMENT_VARIABLE: "shared"}):
        context.opp_denials.append(call(context, identity()))


@then("the search is refused without reserving money or touching X")
def no_spend(context):
    assert [result["error"] for result in context.opp_denials] == [
        "forbidden", "forbidden", "forbidden", "search_invalid_input", "not_configured",
    ]
    context.opp_ledger.assert_not_called()
    context.opp_accounts.access_token.assert_not_called()
    context.opp_open.assert_not_called()
    assert not context.opp_table.scan()["Items"]


@when("a signed-in editor requests opportunities twice")
def two_searches(context):
    context.opp_results = [call(context, identity()), call(context, identity())]


@then("the second search is stopped before contacting X")
def hit_limit(context):
    first, second = context.opp_results
    assert first["ok"], first
    assert second["error"] == "search_budget_exhausted"
    context.opp_accounts.access_token.assert_called_once()
    context.opp_open.assert_called_once()
    assert int(context.opp_table.scan()["Items"][0]["microUsd"]) == 150000


@when("an admin's CLI credential tries to change the stored search settings")
def unauthorized_settings(context):
    changed = {"settings": {"opportunities": {"enabled": True, "budget": "10", "postPrice": "0.001", "userPrice": "0.001"}}}
    context.opp_answer = call(context, identity(role="admin", client="agent-cli"), changed, operation="announcementsSaveSettings")
    context.opp_foreign_change = call(context, identity(role="admin", tenant="beta"), changed, operation="announcementsSaveSettings")


@then("the search settings are saved for that admin and refused for the other site")
def search_settings_saved(context):
    assert context.opp_answer["ok"] is True, context.opp_answer
    assert context.opp_foreign_change["error"] == "forbidden"
    assert context.opp_settings.save.call_count == 1


@given("the site records search runs")
def record_runs(context):
    context.opportunity_run_store = RunStore(context.opp_table, "alpha")
    context.opportunity_run_store_factory = lambda: context.opportunity_run_store


@given("X returns no posts for the query")
def empty_search(context):
    context.opp_open.side_effect = lambda *_a, **_kw: BytesIO(b'{"data":[]}')


@given("X times out after the search budget was reserved")
def timeout_search(context):
    context.opp_open.side_effect = URLError("test timeout")


@given("the site's search run store cannot start a run")
def unavailable_run_store(context):
    context.opportunity_run_store_factory = Mock(side_effect=RuntimeError("test storage failure"))


@then('the run has status "{status}" and shows no saved X content')
def check_run_receipt(context, status):
    answer = context.opp_answer
    assert answer["ok"] == (status in {"completed", "empty"}), answer
    key = context.opportunity_run_store.key(answer["runId"])
    row = context.opp_table.get_item(Key=key)["Item"]
    assert row["status"] == status
    assert row["query"] == QUERY and row["maxResults"] == 10 and row["actorSubject"]
    assert row["startedAt"] <= row["completedAt"]
    assert row["ttl"] == int((datetime.fromisoformat(row["startedAt"]) + timedelta(days=30)).timestamp())
    assert row["reservedUsd"] == "0.150"
    assert "capture" not in row and "text" not in row and TOKEN not in str(row)
    other_key = RunStore(context.opp_table, "beta").key(answer["runId"])
    assert "Item" not in context.opp_table.get_item(Key=other_key)
    expected = {"completed": {"postsReturnedByX": 4, "usersReturnedByX": 3, "publicPosts": 1,
                              "reservedUsd": "0.150", "estimatedUsd": "0.050"},
                "empty": {"postsReturnedByX": 0, "usersReturnedByX": 0, "publicPosts": 0,
                          "reservedUsd": "0.150", "estimatedUsd": "0.000"},
                "failed": {"errorCode": "search_unreachable"}}
    assert row["resultSummary"] == expected[status], row


@then("the search stops before any budget reservation or X request")
def unavailable_does_not_spend(context):
    assert context.opp_answer["error"] == "search_run_store_unavailable"
    assert not context.opp_open.called
    assert not context.opp_ledger.called


@then("the second run records the budget refusal without making a second request")
def budget_refusal_receipt(context):
    rows = context.opp_table.query(
        KeyConditionExpression="pk = :partition AND begins_with(sk, :runs)",
        ExpressionAttributeValues={":partition": "OPPORTUNITY_RUN#alpha", ":runs": "RUN#"},
        ScanIndexForward=False,
    )["Items"]
    assert [row["status"] for row in rows] == ["refused", "completed"]
    assert rows[0]["resultSummary"] == {"errorCode": "search_budget_exhausted"}
    assert "reservedUsd" not in rows[0]
    assert context.opp_open.call_count == 1


@given("the site's first reservation receipt update fails")
def fail_reservation_receipt(context):
    context.opportunity_run_store.reserve = Mock(side_effect=RuntimeError("test receipt update failure"))


@then("the editor sees that allowance was reserved without an X request")
def allowance_held_without_search(context):
    answer = context.opp_answer
    assert not answer["ok"] and answer["error"] == "search_reservation_receipt_failed", answer
    assert "Nothing was searched on X" in answer["message"] and "$0.150 was reserved" in answer["message"]
    context.opp_accounts.access_token.assert_not_called()
    context.opp_open.assert_not_called()
    rows = [row for row in context.opp_table.scan()["Items"] if row["pk"].startswith("SPEND#alpha#x:5:opportunities#")]
    assert len(rows) == 1 and int(rows[0]["microUsd"]) == 150_000


@then("the failed receipt explains the reserved allowance and zero provider calls")
def recovered_reservation_receipt(context):
    key = context.opportunity_run_store.key(context.opp_answer["runId"])
    row = context.opp_table.get_item(Key=key)["Item"]
    assert row["status"] == "failed" and row["reservedUsd"] == "0.150"
    assert row["resultSummary"] == {"errorCode": "search_reservation_receipt_failed", "providerRequestMade": False}


@given("the site's receipt recovery write also fails")
def fail_recovery_receipt(context):
    context.opportunity_run_store.finish = Mock(side_effect=RuntimeError("test recovery write failure"))


@then("the response says the receipt could not be saved")
def no_saved_receipt(context):
    answer = context.opp_answer
    assert "The run receipt could not be saved." in answer["message"]
    row = context.opp_table.get_item(Key=context.opportunity_run_store.key(answer["runId"]))["Item"]
    assert row["status"] == "running" and "reservedUsd" not in row


@given("both recent and expired search receipts exist")
def seeded_history(context):
    now = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)
    context.opportunity_run_store.clock = lambda: now
    table = context.opp_table
    expired = RunStore(table, "alpha", clock=lambda: now - timedelta(days=31))
    expired.start("expired row", 10, "expired user")
    RunStore(table, "beta", clock=lambda: now).start("other tenant", 10, "other user")
    for i in range(12):
        store = RunStore(table, "alpha", clock=lambda: now - timedelta(minutes=i * 3))
        run_id = store.start(f"search {i}", 10, "editor-subject")
        if i != 6:
            store.reserve(run_id, "0.150")
            store.finish(run_id, "completed", {"publicPosts": 2, "estimatedUsd": "0.010", "capture": "private fixture"})
        else:
            context.abandoned_key = store.key(run_id)


@when("a signed-in editor pages through search history")
def read_history(context):
    first = call(context, identity(), {}, RUN_HISTORY)
    assert first["ok"] and first["nextCursor"], first
    second = call(context, identity(), {"cursor": first["nextCursor"]}, RUN_HISTORY)
    assert second["ok"] and second["nextCursor"] is None, second
    context.history = first["runs"] + second["runs"]
    assert (len(first["runs"]), len(second["runs"])) == (10, 2)
    assert call(context, identity(), {"tenantId": "beta"}, RUN_HISTORY)["error"] == "history_invalid_input"
    assert call(context, identity(), {"cursor": "OPPORTUNITY_RUN#beta"}, RUN_HISTORY)["error"] == "history_invalid_input"


@then("only unexpired site receipts appear in latest-first order")
def history_order(context):
    assert [row["query"] for row in context.history] == [f"search {i}" for i in range(12)]
    assert context.history[0]["summary"] == {"publicPosts": 2, "estimatedUsd": "0.010"}
    assert context.history[0]["reservedUsd"] == "0.150"


@then("an abandoned run appears interrupted without changing its saved status")
def interrupted_history(context):
    assert context.history[6]["status"] == "interrupted"
    assert context.opp_table.get_item(Key=context.abandoned_key)["Item"]["status"] == "running"


@then("reading history reads no provider content and contacts no X account")
def no_provider_history(context):
    response = json.dumps(context.history)
    for forbidden in ("actorSubject", "editor-subject", "capture", "private fixture"):
        assert forbidden not in response
    context.opp_accounts.status.assert_not_called()
    context.opp_accounts.access_token.assert_not_called()
    context.opp_ledger.assert_not_called()
    context.opp_open.assert_not_called()


@when("another site's editor and a reader try to read history")
def history_denied(context):
    context.opportunity_run_store_factory = Mock(return_value=context.opportunity_run_store)
    context.history_denials = [call(context, who, {}, RUN_HISTORY) for who in (identity(tenant="beta"), identity(role="member"))]


@then("all history requests are refused before opening the store")
def no_foreign_history(context):
    assert [answer["error"] for answer in context.history_denials] == ["forbidden", "forbidden"]
    context.opportunity_run_store_factory.assert_not_called()


@when("two searches complete, a third fails after reserving, and a fourth is refused under a 45-cent cap")
def pilot_allowance_sequence(context):
    options = context.opp_settings.read.return_value["opportunities"]
    options["budget"] = "0.45"
    context.sequence = [call(context, identity(), {"query": f"audit {i}", "maxResults": 10}) for i in (1, 2)]
    context.opp_open.side_effect = URLError("test timeout")
    context.sequence += [call(context, identity(), {"query": f"audit {i}", "maxResults": 10}) for i in (3, 4)]
    options["enabled"] = False


@then("the editor can reopen all four receipts with paid search disabled and no additional X request")
def disabled_history_sequence(context):
    result = call(context, identity(), {}, RUN_HISTORY)
    assert result["ok"], result
    runs = result["runs"]
    assert [run["runId"] for run in runs] == [result["runId"] for result in reversed(context.sequence)]
    assert [run["status"] for run in runs] == ["refused", "failed", "completed", "completed"]
    assert [run.get("reservedUsd") for run in runs] == [None, "0.150", "0.150", "0.150"]
    assert [run["summary"].get("errorCode") for run in runs] == ["search_budget_exhausted", "search_unreachable", None, None]
    assert context.opp_open.call_count == context.opp_accounts.status.call_count - 1 == 3
    assert context.opp_accounts.access_token.call_count == 3
    spend = [row for row in context.opp_table.scan()["Items"] if row["pk"].startswith("SPEND#alpha#x:5:opportunities#")]
    assert len(spend) == 1 and int(spend[0]["microUsd"]) == 450_000


@when("a run still has no outcome at 59 and 60 seconds")
def simulate_abandoned_run(context):
    start = datetime(2026, 11, 30, 18, 0, tzinfo=timezone.utc)
    store = context.opportunity_run_store
    store.clock = lambda: start
    context.grace_run = store.start("abandoned", 10, "editor-subject")
    context.grace_reads = []
    for seconds in (59, 60):
        store.clock = lambda seconds=seconds: start + timedelta(seconds=seconds)
        context.grace_reads.append(call(context, identity(), {}, RUN_HISTORY))


@then("the display changes from in progress to interrupted without retrying the run")
def verify_grace(context):
    assert [result["runs"][0]["status"] for result in context.grace_reads] == ["running", "interrupted"]
    row = context.opp_table.get_item(Key=context.opportunity_run_store.key(context.grace_run))["Item"]
    assert row["status"] == "running"
    context.opp_open.assert_not_called()
    context.opp_ledger.assert_not_called()


def reviewed_contribution(action="saved", target="102"):
    from papyrus_content.announcements.opportunity_decisions import ReviewDecision

    return ReviewDecision(
        "100", target, "reference-independent-audit",
        "20261130T211300123456Z-29f9d077-652d-42f1-9818-276605553a4c",
        action, "" if action == "dismissed" else "This audit lists query reasons, not returned plates.",
        "Already answered" if action == "dismissed" else "Check the limits described in the report.",
    )


@when("an editor records a sourced contribution against a ranked X target")
def records_contribution(context):
    from papyrus_content.announcements.opportunity_decisions import DecisionStore

    context.decision_store = DecisionStore(context.opp_table, "alpha")
    assert context.decision_store.record(reviewed_contribution(), "editor-subject").outcome == "recorded"


@then("the saved decision reopens with the source, exact target, and editor draft")
def reopens_decision(context):
    row = context.decision_store.get("100")
    assert row["action"] == "saved"
    assert row["target_post_id"] == "102" and row["conversation_id"] == "100"
    assert row["reference_id"] == "reference-independent-audit"
    assert row["draft"] == "This audit lists query reasons, not returned plates."
    assert set(row) == {"action", "target_post_id", "conversation_id", "reference_id",
                        "draft", "reason", "run_id", "decidedAt"}
    stored = context.opp_table.scan()["Items"]
    assert len(stored) == 1 and stored[0]["actorSubject"] == "editor-subject"
    assert set(stored[0]) == set(row) | {"pk", "sk", "actorSubject"}


@when("the first site dismisses a conversation and later sees a different target in it")
def dismiss_and_replay(context):
    from papyrus_content.announcements.opportunity_decisions import DecisionStore

    context.first_decision_store = DecisionStore(context.opp_table, "alpha")
    context.second_decision_store = DecisionStore(context.opp_table, "beta")
    assert context.first_decision_store.record(reviewed_contribution("dismissed"), "alpha-editor").outcome == "recorded"
    context.replay = context.first_decision_store.record(reviewed_contribution(target="103"), "later-editor")


@then("the first decision survives and the other site can save the conversation")
def separate_decisions(context):
    assert context.replay.outcome == "conflict"
    first = context.first_decision_store.get("100")
    assert context.replay.decision == first
    assert first["action"] == "dismissed" and first["draft"] == ""
    assert first["target_post_id"] == "102" and first["reason"] == "Already answered"
    assert context.second_decision_store.get("100") is None
    assert context.second_decision_store.record(reviewed_contribution(target="103"), "beta-editor").outcome == "recorded"
    assert context.second_decision_store.get("100")["target_post_id"] == "103"
    assert context.first_decision_store.get("100") == first


@then("recording and reopening required no X calls")
def no_x_for_decisions(context):
    context.opp_open.assert_not_called()
    context.opp_accounts.access_token.assert_not_called()
    context.opp_ledger.assert_not_called()


@when("the save commits but the editor loses the response and retries the same decision")
def retry_lost_response(context):
    from papyrus_content.announcements.opportunity_decisions import DecisionStore

    now = datetime(2026, 11, 30, 21, 14, tzinfo=timezone.utc)
    store = DecisionStore(context.opp_table, "alpha", clock=lambda: now)
    put = context.opp_table.put_item

    def commit_then_timeout(**kwargs):
        put(**kwargs)
        raise TimeoutError("response lost after commit")

    decision = reviewed_contribution()
    with patch.object(context.opp_table, "put_item", side_effect=commit_then_timeout):
        try:
            store.record(decision, "editor-subject")
        except TimeoutError:
            pass
        else:
            assert False, "The first save must lose its response after Dynamo accepted it."
    context.retried_decision = DecisionStore(
        context.opp_table, "alpha", clock=lambda: now + timedelta(minutes=1),
    ).record(decision, "editor-subject")


@then("the retry confirms the original decision and its timestamp without updating it")
def retry_confirms_original(context):
    assert context.retried_decision.outcome == "confirmed_retry"
    assert context.retried_decision.decision["decidedAt"] == "2026-11-30T21:14:00+00:00"
    assert context.retried_decision.decision["target_post_id"] == "102"
    assert context.opp_table.scan()["Count"] == 1


REF = "reference-a-v1"

def editor(context, operation, body, *, who=None):
    from papyrus_content.image_service import handle as editor_door

    def dispatch(field, caller, payload):
        if field == PAID_SEARCH and "requestId" not in payload:
            payload = {**payload, "requestId": str(uuid4())}
        return handle_event(amplify_function_event(
            "Query" if field == "opportunitiesInbox" else "Mutation", field, {"input": json.dumps(payload)}, caller),
            context.opp_accounts, context.opp_settings, context.opp_ledger,
            run_store=lambda: RunStore(context.opp_table, "alpha"),
            reference_lookup=lambda ref: context.inbox_references.get(ref))

    caller = who or identity()
    if operation == PAID_SEARCH:
        return dispatch(operation, caller, body)
    read = operation == "opportunitiesInbox"
    return editor_door(amplify_function_event(
        "Query" if read else "Mutation", "announcementsRead" if read else "announcementsWrite",
        {"op": "opportunities_inbox" if read else "opportunities_decide",
         "input": json.dumps(body), **({} if read else {"requestId": "test-review"})}, caller),
        opportunity_dispatch=dispatch)


@given("a newsroom editor briefs an accepted Reference for the search")
def brief(context):
    context.inbox_references = {
        REF: {"tenantId": "alpha", "title": "Official audit", "sourceUri": "https://example.org/audit",
              "curationStatus": "accepted", "versionState": "current"},
        "foreign": {"tenantId": "beta", "title": "Private source", "sourceUri": "https://example.org/private",
                    "curationStatus": "accepted", "versionState": "current"},
    }
    context.opp_settings.read.return_value["opportunities"]["budget"] = "0.30"
    context.inbox_inputs = {"query": QUERY, "maxResults": 10, "brief": {
        "referenceId": REF, "keywords": ["independent audit"], "evidence": "The auditor reports missing requests.",
        "contribution": "The report records logins without written requests.",
    }}


def decide(context, result, action="saved", **override):
    candidate = result["candidate"]
    values = {"run_id": result["runId"], "reference_id": REF, "target_post_id": candidate["target_post_id"],
              "conversation_id": candidate["conversation_id"], "action": action, "reason": "",
              "draft": "A useful sourced note." if action == "saved" else ""}
    return editor(context, "opportunitiesDecide", {**values, **override})


@when("the editor searches and saves the suggested contribution")
def search_and_save(context):
    context.inbox_result = editor(context, "opportunitiesXSearch", context.inbox_inputs)
    assert context.inbox_result["candidate"]["supporting_passage"] == "The auditor reports missing requests."
    assert not context.inbox_result["candidate"]["coverage"]["live_target_checked"]
    context.inbox_saved = decide(context, context.inbox_result)


@then("the inbox reopens the same decision without searching X again")
def reopen(context):
    result = editor(context, "opportunitiesInbox", {})
    assert result["decisions"] == [context.inbox_saved["decision"]]
    assert result["decisions"][0]["draft"] == "A useful sourced note."
    assert context.opp_open.call_count == 1


@then("substituting another target or Reference does not record a decision")
def refuses_changed_binding(context):
    for change in ({"target_post_id": "200"}, {"reference_id": "foreign"}, {"run_id": "other"}):
        assert not decide(context, context.inbox_result, **change)["ok"]
    assert len(editor(context, "opportunitiesInbox", {})["decisions"]) == 1
    assert not editor(context, "opportunitiesInbox", {}, who=identity(tenant="beta"))["ok"]
    assert context.opp_open.call_count == 1


@when("the editor dismisses its suggestion and runs the search again")
def dismiss_and_repeat(context):
    result = editor(context, "opportunitiesXSearch", context.inbox_inputs)
    assert decide(context, result, "dismissed")["ok"]
    context.inbox_repeat = editor(context, "opportunitiesXSearch", context.inbox_inputs)


@then("the next search has no suggestion for the dismissed conversation")
def repeats_without_suggestion(context):
    assert context.inbox_repeat["ok"] and context.inbox_repeat["candidate"] is None
    assert context.opp_open.call_count == 2


@when("the editor searches with a Reference from another site")
def foreign_reference(context):
    context.inbox_inputs["brief"]["referenceId"] = "foreign"
    context.inbox_result = editor(context, "opportunitiesXSearch", context.inbox_inputs)


@then("the newsroom refuses before contacting X")
def refusal(context):
    assert context.inbox_result["error"] == "opportunity_reference_unavailable"
    assert context.opp_open.call_count == 0


# --- a signed-in command line or agent searches for one Reference (PPY-676294) ---------------------------------------------------------------------------------


def cli_search(reference="ref-1", request_id=REQUEST_ID):
    return {"query": QUERY, "maxResults": 10, "referenceId": reference, "requestId": request_id}


def admin_save(context, who, opportunities):
    return call(context, who, {"settings": {"opportunities": opportunities}}, operation="announcementsSaveSettings")


@given("an accepted Reference rated {stars:d} stars was accepted {days:d} days ago")
def rated_reference(context, stars, days):
    when = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    context.opp_references = {"ref-1": {"tenantId": "alpha", "versionState": "current", "curationStatus": "accepted", "starRating": stars, "curationStatusUpdatedAt": when,
                                         "title": "A Reference", "sourceUri": "https://example.test/source"}}
    context.opp_reference_lookup = lambda reference_id: context.opp_references.get(reference_id)
    context.opportunity_run_store = RunStore(context.opp_table, "alpha")
    context.opportunity_run_store_factory = lambda: context.opportunity_run_store


@when("a signed-in editor's command line searches for the Reference")
def cli_searches(context):
    context.opp_answer = call(context, identity(role="editor", client="agent-cli"), cli_search())


@then("the answer is the public posts and a saved receipt, and X received one search")
def cli_answer(context):
    answer = context.opp_answer
    assert answer["ok"], answer
    assert answer["capture"][QUERY]["data"] == [{"id": "100", "conversation_id": "100", "text": "Can we get an independent audit?"}]
    assert TOKEN not in json.dumps(answer)
    row = context.opp_table.get_item(Key=context.opportunity_run_store.key(answer["runId"]))["Item"]
    assert row["status"] == "completed" and row["actorSubject"] == "sub-tester" and row["reservedUsd"] == "0.150"
    x_read_only(context)


@when("a reader, an IAM role and a foreign site's editor try to search for the Reference")
def cli_denied(context):
    iam = {"accountId": "123456789012", "userArn": "arn:aws:iam::123456789012:role/operator"}
    cases = (identity(role="member", client="agent-cli"), iam, identity(role="admin", client="agent-cli", tenant="beta"))
    context.opp_denials = [call(context, who, cli_search()) for who in cases]


@then("each is refused and nothing was reserved or sent to X")
def cli_denied_nothing(context):
    assert [answer["error"] for answer in context.opp_denials] == ["forbidden", "forbidden", "forbidden"], context.opp_denials
    context.opp_ledger.assert_not_called()
    context.opp_accounts.access_token.assert_not_called()
    context.opp_open.assert_not_called()
    assert not [row for row in context.opp_table.scan()["Items"] if row["pk"].startswith("OPPORTUNITY_RUN#")]


@when("the command line sends the same request twice")
def cli_twice(context):
    who = identity(role="admin", client="agent-cli")
    context.opp_results = [call(context, who, cli_search()), call(context, who, cli_search())]


@then("the repeat is refused naming the first run, and only one reservation and one X search were made")
def cli_replay(context):
    first, second = context.opp_results
    assert first["ok"], first
    assert second["error"] == "search_replayed" and first["runId"] in second["message"], second
    context.opp_open.assert_called_once()
    rows = [row for row in context.opp_table.scan()["Items"] if row["pk"].startswith("SPEND#")]
    assert len(rows) == 1 and int(rows[0]["microUsd"]) == 150000


@when("the command line searches with a different request id after the allowance is used")
def cli_new_id_after_cap(context):
    who = identity(role="admin", client="agent-cli")
    context.opp_results = [call(context, who, cli_search()), call(context, who, cli_search(request_id=OTHER_REQUEST_ID))]


@then("the second search is refused for the allowance without contacting X")
def cli_cap(context):
    assert context.opp_results[1]["error"] == "search_budget_exhausted", context.opp_results[1]
    context.opp_open.assert_called_once()


@when("the command line searches for a Reference that does not qualify")
def cli_bad_reference(context):
    who = identity(role="admin", client="agent-cli")
    context.opp_answer = call(context, who, cli_search())
    context.opp_missing = call(context, who, cli_search("unknown-reference", str(UUID(int=3))))


@then("it is refused before anything is reserved or any request id is used")
def cli_reference_refused(context):
    assert context.opp_answer["error"] == "opportunity_reference_unavailable", context.opp_answer
    assert context.opp_missing["error"] == "opportunity_reference_unavailable", context.opp_missing
    context.opp_ledger.assert_not_called()
    context.opp_open.assert_not_called()
    assert not [row for row in context.opp_table.scan()["Items"] if row["pk"].startswith("OPPORTUNITY_RUN#")]


@when("an agent working in a signed-in admin's session searches for the Reference")
def agent_in_session_searches(context):
    context.opp_answer = call(context, identity(role="admin", client="agent-mcp"), cli_search())


@given("X rate limits the search")
def x_rate_limits(context):
    from urllib.error import HTTPError

    context.opp_open.side_effect = HTTPError("https://api.x.com", 429, "do not include raw X body", {}, BytesIO(b"provider detail"))


@then("the editor is told X is rate limiting, with no provider text, and no second request was sent")
def rate_limit_words(context):
    answer = context.opp_answer
    assert answer["error"] == "search_provider_rate_limited" and "rate limiting" in answer["message"], answer
    assert "provider detail" not in json.dumps(answer)
    context.opp_open.assert_called_once()


# --- the same search, for any query, from an agent or command-line session (no Reference needed) ----------------------------------------------------------------


def general_search(request_id=REQUEST_ID, query=QUERY):
    body = {"query": query, "maxResults": 10}
    return {**body, "requestId": request_id} if request_id else {**body, "noRequestId": True}


@when("a signed-in editor's command line runs a general search with no Reference")
def general_searches(context):
    context.opp_answer = call(context, identity(role="editor", client="agent-cli"), general_search(query="any topic at all"))


@then("the answer is the public posts and a saved receipt without any Reference check")
def general_answer(context):
    assert context.opp_answer["ok"], context.opp_answer
    row = context.opp_table.get_item(Key=context.opportunity_run_store.key(context.opp_answer["runId"]))["Item"]
    assert row["status"] == "completed" and row["query"] == "any topic at all" and row["reservedUsd"] == "0.150"
    context.opp_open.assert_called_once()


@when("an agent's session sends the same general search twice")
def general_twice(context):
    who = identity(role="admin", client="agent-mcp")
    context.opp_results = [call(context, who, general_search()), call(context, who, general_search())]


@when("an agent's session sends a general search with a different request id after the allowance is used")
def general_new_id(context):
    who = identity(role="admin", client="agent-mcp")
    context.opp_results = [call(context, who, general_search()), call(context, who, general_search(str(UUID(int=7))))]


@when("a reader and a session with no site rights send a general search")
def general_denied(context):
    context.opp_denials = [call(context, who, general_search()) for who in (identity(role="member", client="agent-cli"), {"accountId": "123456789012", "sub": "x"})]


@then("both are refused and nothing was reserved or sent to X")
def general_denied_nothing(context):
    assert all(not answer["ok"] and answer["error"] in {"forbidden"} for answer in context.opp_denials), context.opp_denials
    context.opp_ledger.assert_not_called()
    context.opp_open.assert_not_called()
    assert not [row for row in context.opp_table.scan()["Items"] if row["pk"].startswith("OPPORTUNITY_RUN#")]


@when("a signed-in editor sends a general search with no request id")
def general_no_id(context):
    context.opp_answer = call(context, identity(role="editor", client="agent-cli"), general_search(request_id=None))


@then("it is refused as an invalid search and nothing was reserved or sent to X")
def general_no_id_refused(context):
    assert context.opp_answer["error"] == "search_invalid_input", context.opp_answer
    context.opp_ledger.assert_not_called()
    context.opp_open.assert_not_called()
