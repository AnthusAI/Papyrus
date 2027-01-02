from behave import given, then, when

from papyrus_content import agent_catch_up as catching_up
from papyrus_content import item_change_feed as feed

SITE = feed.Site(publication_id="site", appsync_endpoint="https://example.test/graphql", tenant_id="tenant-1")
RULING = {"id": "ruling-1-v3", "lineageId": "ruling-1", "stage": "reporting", "type": "ruling", "section": "rulings", "updatedAt": "2026-12-21T20:50:00Z"}
FACT_CHECK = {"itemId": "step-fc-v2", "storyLineageId": "ruling-1", "stepKey": "fact_check", "state": "done", "actorKind": "agent", "actorLabel": "Ruling fact-checker",
              "changedAt": "2026-12-21T20:45:00Z"}
LISTENERS = {"changes": {"Item/step_changed": [{"agent": "copy-edit", "responsibility": "improve", "procedure": "story.copy_edit",
                                                "filter": {"step": "fact_check", "state": "done", "actorKind": "agent"}}]}}


class CatchUpSite:
    def __init__(self, enabled=True, runs=()):
        self.automation, self.runs = {"id": "copy-edit", "enabled": enabled}, list(runs)

    def get_record(self, model, record_id):
        return self.automation

    def list_by_index(self, index, key, **options):
        return self.runs


@given("a ruling whose fact check was closed by an agent before the copy edit agent listened for it")
def step_ruling(context):
    context.catch_up_enabled, context.catch_up_runs, context.catch_up_sent, context.catch_up_refusal = True, [], [], None


@given("the copy edit agent already has a run for that wake")
def step_already_ran(context):
    key = catching_up.requests_for("copy-edit", RULING, [FACT_CHECK], LISTENERS, SITE)[0]["wakeKey"]
    context.catch_up_runs = [{"id": "run-1", "requestedAt": "2026-12-22T00:00:00Z", "wake": {"wakeKey": key}}]


@given("the copy edit agent is switched off")
def step_switched_off(context):
    context.catch_up_enabled = False


def _catch_up(context, send):
    try:
        context.catch_up_answer = catching_up.catch_up(client=CatchUpSite(context.catch_up_enabled, context.catch_up_runs), story=RULING, steps=[FACT_CHECK], agent="copy-edit",
                                                       index=LISTENERS, site=SITE, send=context.catch_up_sent.append if send else None)
    except catching_up.CatchUpError as error:
        context.catch_up_refusal = error


@when("the copy edit agent is caught up on the ruling without sending")
def step_dry(context):
    _catch_up(context, False)


@when("the copy edit agent is caught up on the ruling and the wakes are sent")
def step_send(context):
    _catch_up(context, True)


@then("the catch-up lists one wake for the closed fact check")
def step_lists(context):
    assert len(context.catch_up_answer["wakes"]) == 1 and context.catch_up_answer["wakes"][0]["what"] == "step_changed"


@then("the catch-up sent no wake")
def step_none(context):
    assert context.catch_up_sent == []


@then("the catch-up sent one wake")
def step_one(context):
    assert len(context.catch_up_sent) == 1


@then("the wake has the key the change feed would have made")
def step_key(context):
    assert context.catch_up_sent[0]["wakeKey"].endswith("|ruling-1|step-fc-v2|step_changed")


@then("the catch-up reports the wake as already run")
def step_reports(context):
    assert context.catch_up_answer["wakes"][0]["alreadyRan"] is True


@then("the catch-up is refused because the agent is switched off")
def step_refused(context):
    assert context.catch_up_refusal is not None and context.catch_up_refusal.code == "constraint_conflict"
