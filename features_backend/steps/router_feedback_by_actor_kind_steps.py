"""Router feedback by recorded actor kind (features_backend/references/router-feedback-by-actor-kind.feature). The Cyclotron and the backend are fakes."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import test_monitoring_router as tr  # noqa: E402

TARGET = "reference-anth-us-101"   # the delivered Reference of the "anth-us" publication in the router fixtures


def deliver(context, row):
    from papyrus_content.monitoring_cloud import DynamoStore, run_collection
    table = tr.FakeTable()
    table.put_item(tr.COLLECTOR_CONFIG)
    run_collection(DynamoStore(table), "hn", fetch=lambda url: tr.FEED, now=1000)
    context.feedback_store, context.feedback_cyclotron = tr.setup_router(table)
    tr.go(table, context.feedback_store, context.feedback_cyclotron, deliver=tr.Delivery())
    context.feedback_table, context.feedback_row = table, row


@given('a delivered Reference accepted by "{label}" with the recorded actor kind "{kind}"')
def step_kind(context, label, kind):
    deliver(context, tr.ref("accepted", label, kind=kind))


@given('a delivered Reference accepted by "{label}" with no recorded actor kind')
def step_no_kind(context, label):
    deliver(context, tr.ref("accepted", label, kind=None))


@given('a delivered Reference accepted by the agent "{label}" on the recorded instruction of "{person}"')
def step_instructed(context, label, person):
    deliver(context, tr.ref("accepted", label, kind="agent", delegation={"onInstructionOf": person, "instruction": "Accept it."}))


@when("the router sends feedback")
def step_send(context):
    context.feedback_result = tr.feedback_run(context.feedback_table, context.feedback_store, context.feedback_cyclotron, {TARGET: context.feedback_row})["feedback"]


@then("{sent:d} vote is sent and {unclassified:d} are unclassified")
@then("{sent:d} votes are sent and {unclassified:d} are unclassified")
@then("{sent:d} votes are sent and {unclassified:d} is unclassified")
def step_counts(context, sent, unclassified):
    # The fake serves the one Reference to each of the router fixture's three publications, so the unclassified count is per publication that reads it.
    result = context.feedback_result
    assert result["sent"] == sent and result["unclassified"] == unclassified * 3, result


@then('the vote\'s reviewer is "{reviewer}"')
def step_reviewer(context, reviewer):
    sent = [call[2] for call in context.feedback_cyclotron.posts() if call[2]["operation"] == "feedback"]
    assert sent and sent[0]["payload"]["reviewer"] == reviewer, sent
