from pathlib import Path
import sys

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_monitoring_router as tr  # noqa: E402
import test_monitoring_router_redecide as rd  # noqa: E402

REFERENCES = {"reference-anth-us-101": tr.ref("accepted", "user:sub-1"), "reference-p-apyr-us-101": tr.ref("rejected", "user:sub-2")}


@given("a story decided and delivered for three publications under an earlier run")
def step_decided(context):
    context.table_ = tr.collected_table(tr.ONE_FEED)
    context.store, context.cyclotron = tr.delivered_table(context.table_)
    context.route_before = dict(context.table_.items[rd.ROUTE])
    context.deliv_key = ("MONITOR#hn", "DELIV#anth-us#reference-anth-us-101")
    context.deliv_before = dict(context.table_.items[context.deliv_key])
    context.delivery = tr.Delivery()


@given("editors have voted on its References and the votes were sent")
def step_voted(context):
    tr.feedback_run(context.table_, context.store, context.cyclotron, REFERENCES)
    context.first_votes = len(_votes(context))


def _votes(context):
    return [c for c in context.cyclotron.posts() if c[2]["operation"] == "feedback"]


@when("an operator redecides the story for one publication under the current run")
def step_redecide(context):
    rd.new_run(context.table_)
    context.result = rd.redecide(context.table_, context.store, context.cyclotron, deliver=context.delivery)


@when("an operator redecides the story without the run having changed")
def step_redecide_same(context):
    context.result = rd.redecide(context.table_, context.store, context.cyclotron, deliver=context.delivery)


@when("the feedback pass runs")
def step_feedback(context):
    context.feedback = tr.feedback_run(context.table_, context.store, context.cyclotron, REFERENCES, now=6000)


@then("the Cyclotron was asked to decide it for that publication only")
def step_asked(context):
    assert len(rd.decide_posts(context.cyclotron, "anth-us")) == 2 and len(rd.decide_posts(context.cyclotron, "p-apyr-us")) == 1


@then("the Cyclotron was asked to decide it for that publication only once more")
def step_asked_once(context):
    assert len(rd.decide_posts(context.cyclotron, "anth-us")) == 2 and context.delivery.calls == []


@then("the Cyclotron was not asked again")
def step_not_asked(context):
    assert len(rd.decide_posts(context.cyclotron, "anth-us")) == 1 and context.result["alreadyHeld"] == 1


@then("the story's route and delivery were not changed")
def step_unchanged(context):
    assert context.table_.items[rd.ROUTE] == context.route_before and context.delivery.calls == []
    after = context.table_.items[context.deliv_key]
    assert {k: v for k, v in after.items() if not k.startswith("redecided")} == context.deliv_before


@then("the new decision is recorded in its own row")
def step_row(context):
    row = context.table_.items[("MONITOR#hn", "REDECIDE#anth-us#run-2#1#101#000001")]
    assert row["jobs"]["anth-us"]["checked"]["decisionId"] and row["jobs"]["anth-us"]["runId"] == "run-2"


@then("only the vote on the redecided publication was sent again")
def step_again(context):
    assert context.feedback["feedback"]["sent"] == 1 and len(_votes(context)) == context.first_votes + 1


@then("the next feedback pass sends nothing")
def step_nothing(context):
    assert tr.feedback_run(context.table_, context.store, context.cyclotron, REFERENCES, now=7000)["feedback"]["sent"] == 0
