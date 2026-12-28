"""The withdrawal of a sent X post through the site's runner (features_backend/announcements/announcement-withdraw-by-the-runner.feature). No network, no AWS, no real X account."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content import agent_wakes  # noqa: E402
from papyrus_content.announcements import withdraw_wake  # noqa: E402
from papyrus_content.announcements.deliveries import Deliveries, Plan  # noqa: E402
from papyrus_content.announcements.fakes import FakeX, StoryRecordsBackend  # noqa: E402
from papyrus_content.announcements.records import DELIVERY_WITHDRAWN, SENT, json_list  # noqa: E402
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles  # noqa: E402
from papyrus_content.announcements.review_handlers import withdraw  # noqa: E402
from papyrus_content.announcements.x_channel import XChannel  # noqa: E402
from papyrus_content.images.handlers import Caller, ImageOperationError  # noqa: E402

MOMENT = "2026-12-28T04:00:00Z"
POST_WORDS = "A look at secrets.\n\nhttps://machines.example/s?utm_source=x"
WIRED = {"PAPYRUS_AGENT_PUBLICATION_ID": "mom", "PAPYRUS_GRAPHQL_ENDPOINT": "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql", "PAPYRUS_TENANT_ID": "alpha"}
EDITOR = Caller(kind="person", subject="ellie", is_admin=False)


class RefusingX:
    def delivery(self, event_id):
        return None


def build_the_sent_post(context, environment):
    context.backend = StoryRecordsBackend()
    context.files = MemoryDeliveryFiles(context.backend)
    context.deliveries = Deliveries(context.backend, context.files)
    context.x = FakeX()
    context.environment = environment
    context.queue = []
    context.refusal = None
    context.answer = None
    original_sender = agent_wakes.wake_sender
    agent_wakes.wake_sender = lambda sqs=None: context.queue.append
    context.add_cleanup(setattr, agent_wakes, "wake_sender", original_sender)
    row = context.deliveries.create("announcement-1", Plan(channel="x", account_id="mom", approval="none", approval_policy="test", text=POST_WORDS), release_at=MOMENT, by="announce", now=MOMENT)
    context.backend.records["Delivery"][row["id"]]["attempts"] = [{"number": 1, "outcome": "sent", "eventId": "event-1"}]
    XChannel(context.x).submit({"id": row["id"], "channel": "x", "accountId": "mom"}, POST_WORDS, "event-1")
    context.x.deliver("event-1")
    context.delivery_id = context.deliveries.finish(context.deliveries.get(row["id"]), SENT, by="worker", note="sent", now=MOMENT)["id"]


def the_delivery(context):
    return context.deliveries.get(context.delivery_id)


@given("a post that went out on X and a site wired to hand withdrawals to its runner")
def _wired(context):
    build_the_sent_post(context, WIRED)


@given("a post that went out on X and a site that cannot hand withdrawals to its runner")
def _not_wired(context):
    build_the_sent_post(context, {})


@when("an editor withdraws the post")
def _withdraw(context):
    try:
        context.answer = withdraw(context.backend, {"delivery": context.delivery_id}, EDITOR, None, context.files, environ=context.environment).result
    except ImageOperationError as refused:
        context.refusal = refused


@when("the runner takes the withdrawal")
def _runner(context):
    context.outcome = withdraw_wake.perform(context.backend, context.delivery_id, "ellie", context.x, now=MOMENT)


@when("the runner takes the withdrawal while X refuses")
def _runner_refused(context):
    context.outcome = withdraw_wake.perform(context.backend, context.delivery_id, "ellie", RefusingX(), now=MOMENT)


@then("the answer says the withdrawal is requested by that editor")
def _requested(context):
    assert context.answer["state"] == "withdrawal_requested" and context.answer["withdrawnBy"] == "ellie", context.answer


@then("exactly one withdrawal wake is on the queue for that Delivery")
def _one_wake(context):
    assert len(context.queue) == 1 and context.queue[0]["withdrawPost"]["deliveryId"] == context.delivery_id, context.queue


@then("the Delivery still reads sent and its history says the withdrawal was requested")
def _still_sent(context):
    row = the_delivery(context)
    assert row["state"] == SENT and withdraw_wake.status_of(row) == withdraw_wake.PENDING


@then("the Delivery reads withdrawn by that editor and the post was deleted once")
def _withdrawn(context):
    row = the_delivery(context)
    assert row["state"] == DELIVERY_WITHDRAWN and "withdrawn by ellie" in json_list(row["history"])[-1]["note"] and context.x.withdrawals == ["event-1"]


@then("the Delivery still reads sent and its history says the deletion failed and why")
def _failed(context):
    row = the_delivery(context)
    assert row["state"] == SENT and withdraw_wake.status_of(row) == withdraw_wake.FAILED and "not up at X" in withdraw_wake.reason_of_last_failure(row)


@then("one flag is raised for a person")
def _flag(context):
    assert len(context.backend.rows("ReviewRequest")) == 1


@then("the withdrawal is refused as service unavailable and nothing is on the queue")
def _unavailable(context):
    assert context.refusal is not None and context.refusal.code == "service_unavailable" and not context.queue
