"""The site's gated write door (features_backend/agents/runner-least-privilege.feature; PPY-eece43). The door is the site function's own code, ``agent_gate.door.serve``."""
from __future__ import annotations

from behave import given, then, when

from papyrus_content.agent_gate import door
from papyrus_content.agent_policy import PolicyState


class Site:
    def __init__(self, responsibility: str, policy_version: int):
        self.run = {"id": "run-1", "responsibility": responsibility, "policyVersion": policy_version}
        self.made: list = []

    def get_record_with_fields(self, model, record_id, fields):
        return self.run if model == "ProcedureRun" and record_id == "run-1" else None

    def create_record(self, model, payload):
        self.made.append((model, payload))


@given('a site whose run "{run}" was decided for "{responsibility}" under policy version {version:d}')
def site(context, run, responsibility, version):
    context.door_site, context.run_version, context.responsibility = Site(responsibility, version), version, responsibility


@given('the site\'s live policy sets "{responsibility}" to "{rung}" at version {version:d}')
def live_policy(context, responsibility, rung, version):
    context.live = PolicyState(version, {"schemaVersion": 1, "site": {}, "agents": {responsibility: {"rung": rung}}})


def _ask(context, model, operation, responsibility=None):
    context.answer = door.serve(context.door_site, {"runId": "run-1", "responsibility": responsibility or context.responsibility, "runPolicyVersion": context.run_version,
                                                    "operations": [operation], "model": model, "verb": "create", "input": {"id": "record-1"}}, read_policy=lambda: context.live)


@when('a write of an Item is asked of the door under "{operation}"')
def ask_item(context, operation):
    _ask(context, "Item", operation)


@when('a write of a "{model}" is asked of the door under "{operation}"')
def ask_model(context, model, operation):
    _ask(context, model, operation)


@when('a run that the site recorded for "{recorded}" asks the door for a write as "{claimed}"')
def ask_as_other(context, recorded, claimed):
    context.door_site.run["responsibility"] = recorded
    _ask(context, "Item", "stories_save_version", claimed)


@then("the door made the write")
def made(context):
    assert context.answer.get("performed") and context.door_site.made, context.answer


@then("the door made no write")
def not_made(context):
    assert context.door_site.made == [], context.answer


@then('the door\'s answer is "{answer}" with policy versions {live:d} and {run:d}')
def answered(context, answer, live, run):
    assert context.answer["answers"][0]["answer"] == answer, context.answer
    assert (context.answer["policyVersion"], context.answer["runPolicyVersion"]) == (live, run)


@then('the door refuses with "{code}" and made no write')
def refuses(context, code):
    assert context.answer.get("ok") is False and context.answer["error"] == code, context.answer
    assert context.door_site.made == []
