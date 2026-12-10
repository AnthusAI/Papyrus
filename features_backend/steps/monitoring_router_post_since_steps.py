from copy import deepcopy
from pathlib import Path
import sys

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_monitoring_router as tr  # noqa: E402
import test_monitoring_router_post_since as tp  # noqa: E402
from papyrus_content import monitoring_router as mr  # noqa: E402
from papyrus_content import reference_prediction_queue as queue  # noqa: E402
from papyrus_content.monitoring import _iso  # noqa: E402
from papyrus_content.monitoring_view import TableViewStore  # noqa: E402

OLD_DISC = ("MONITOR#hn", f"DISC#{tp.OLD_ITEM}#000001")


@given("a live router with one story observed 72 hours ago and one observed 2 hours ago")
def step_two_stories(context):
    context.table_ = tp.old_and_new_table()
    context.store, context.cyclotron = tr.setup_router(context.table_)
    context.old_before = deepcopy(context.table_.items[OLD_DISC])


@given("the router config sets postSinceHours to 48")
def step_bound(context):
    context.table_.items[("MONITOR#hn", "CONFIG#router")]["postSinceHours"] = 48


@when("the router runs now")
def step_run(context):
    context.result = tr.go(context.table_, context.store, context.cyclotron, now=tp.NOW, deliver=getattr(context, "delivery", tr.Delivery()))


@then("only the story observed 2 hours ago was posted to the Cyclotron")
def step_only_new(context):
    assert tp.posted_items(context.cyclotron) == {tp.item(tp.NEW_ITEM)}, tp.posted_items(context.cyclotron)


@then("the story observed 72 hours ago is unchanged and has no route")
def step_old_untouched(context):
    assert context.table_.items[OLD_DISC] == context.old_before
    assert ("MONITOR#hn", f"ROUTE#{tp.OLD_ITEM}#000001") not in context.table_.items


@then("both stories were posted to the Cyclotron")
def step_both(context):
    assert tp.posted_items(context.cyclotron) == {tp.item(tp.OLD_ITEM), tp.item(tp.NEW_ITEM)}


@given("a live router with a prediction request queued 72 hours ago and one queued 2 hours ago")
def step_predictions(context):
    import papyrus_content.records as records
    context.original_upload = records.upload_attachment_body
    records.upload_attachment_body = lambda client, expected, body: None
    context.add_cleanup(setattr, records, "upload_attachment_body", context.original_upload)
    context.table_ = tr.FakeTable()
    context.store, context.cyclotron = tr.setup_router(context.table_)
    context.client = tr.LabAppSync(tp.ENDPOINT_ANTH, tp.CORPUS)
    queue_store = TableViewStore(context.table_, "hn")
    for name, age in (("old", 72), ("new", 2)):
        identifier = f"reference-user-intake-{name}-v1"
        context.client.rows[("Reference", identifier)] = {
            "id": identifier, "lineageId": identifier.removesuffix("-v1"), "versionNumber": 1, "versionState": "current", "corpusId": tp.CORPUS,
            "sourceUri": f"https://example.org/{name}", "title": f"The {name} page", "curationStatus": "pending", "createdAt": "2026-11-05T10:00:00Z",
            "feedStateKey": f"{tp.CORPUS}#unrated", "feedArrivalAt": "2026-11-05T10:00:00.000Z",
            "predictionSortKey": f"0.500000#2026-11-05T10:00:00.000Z#{identifier}"}
        queue.queue_reference_predictions(queue_store, endpoint=tp.ENDPOINT_ANTH, subject="user-intake", now=_iso(tp.NOW - age * tp.HOUR),
                                          references=[{"referenceId": identifier, "sourceUri": f"https://example.org/{name}", "title": f"The {name} page"}])
    context.old_request = deepcopy(tp.lane(context.table_)["reference-user-intake-old-v1"])


@when("the email-references task runs")
def step_email_references(context):
    context.result = tr.go(context.table_, context.store, context.cyclotron, now=tp.NOW, task="email-references", appsync=lambda endpoint: context.client)


@then("only the prediction request queued 2 hours ago was posted and recorded on its Reference")
def step_only_new_prediction(context):
    assert context.result["counts"]["predicted"] == 1 and len(context.cyclotron.posts()) == 1
    assert context.client.rows[("Reference", "reference-user-intake-new-v1")].get("predictionDecidedAt")
    assert not context.client.rows[("Reference", "reference-user-intake-old-v1")].get("predictionDecidedAt")


@then("the prediction request queued 72 hours ago still waits in its lane unchanged")
def step_old_prediction_waits(context):
    assert tp.lane(context.table_) == {"reference-user-intake-old-v1": context.old_request}


@given("a live router whose story observed 72 hours ago was decided and has one delivery still to make")
def step_decided(context):
    context.table_ = tp.old_and_new_table()
    context.store, context.cyclotron = tr.setup_router(context.table_)
    context.delivery = tr.Delivery()
    context.delivery.fail = {"p-apyr-us"}
    tr.go(context.table_, context.store, context.cyclotron, now=tp.NOW - 71 * tp.HOUR, deliver=context.delivery)
    assert tr.routing_of(context.table_)[OLD_DISC[1]] == "decided"
    context.delivery.fail = set()
    context.calls_before, context.posts_before = len(context.delivery.calls), len(context.cyclotron.posts())


@then("the waiting delivery of the old story is made")
def step_delivered(context):
    new_calls = {(pub, source) for pub, source, *_ in context.delivery.calls[context.calls_before:]}
    assert ("p-apyr-us", tp.OLD_ITEM) in new_calls
    assert tr.routing_of(context.table_)[OLD_DISC[1]] == "routed"


@then("the old story was not posted to the Cyclotron again")
def step_not_reposted(context):
    later = context.cyclotron.posts()[context.posts_before:]
    assert tp.item(tp.OLD_ITEM) not in {c[2]["payload"]["item"]["id"] for c in later if c[2].get("operation") == "decide"}


@given("a router config with postSinceHours 0")
def step_bad(context):
    context.raw = tr.router_config(postSinceHours=0)


@then("the router refuses the config naming postSinceHours")
def step_refused(context):
    try:
        mr.validate_router_config(context.raw)
    except ValueError as error:
        assert "postSinceHours" in str(error)
    else:
        raise AssertionError("the config was accepted")


@then("every file with a cyclotron block sets postSinceHours to 48")
def step_files_bound(context):
    bounded = {monitor: config.get("postSinceHours") for monitor, config in context.configs.items() if config.get("cyclotron")}
    assert bounded and all(hours == 48 for hours in bounded.values()), bounded
