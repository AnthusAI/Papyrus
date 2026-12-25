"""The gated write door (features_backend/agents/runner-least-privilege.feature; PPY-eece43). The door is the site function's own code (``agent_gate.door.serve``); the run's side is the real
``GatedClient`` over a client whose GraphQL call is answered by the door."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from behave import given, then, when

from papyrus_content.agent_gate import door, door_client, story_write_gate
from papyrus_content.agent_gate.story_write_gate import StoryWriteRefused, StoryWriteWouldDo
from papyrus_content.agent_policy import PolicyState

WORDS = "words that must not be kept"


class Site:
    def __init__(self, responsibility: str, policy_version: int):
        self.run = {"id": "run-1", "responsibility": responsibility, "policyVersion": policy_version}
        self.made: list = []

    def get_record_with_fields(self, model, record_id, fields):
        return self.run if model == "ProcedureRun" and record_id == "run-1" else None

    def create_record(self, model, payload):
        self.made.append((model, payload))


class RunnerClient:
    tenant_id = "tenant-1"

    def __init__(self, site: Site, policy: PolicyState):
        self.site, self.policy, self.refusal = site, policy, None

    def graphql(self, query, variables):
        return {"agentGatedWrite": json.dumps(door.serve(self.site, json.loads(variables["input"]), read_policy=lambda: self.policy))}


@given('a site whose run "{run}" was decided for "{responsibility}" under policy version {version:d}')
def site(context, run, responsibility, version):
    context.door_site, context.run_version, context.responsibility = Site(responsibility, version), version, responsibility
    context.door_log = Path(tempfile.mkdtemp()) / "conduct.jsonl"


@given('the site\'s live policy sets "{responsibility}" to "{rung}" at version {version:d}')
def live_policy(context, responsibility, rung, version):
    context.live = PolicyState(version, {"schemaVersion": 1, "site": {}, "agents": {responsibility: {"rung": rung}}})


def _write(context, *, as_responsibility, model, operation):
    client = door_client.GatedClient(RunnerClient(context.door_site, context.live), "run-1", as_responsibility, context.run_version,
                                     {story_write_gate.CONDUCT_LOG_KEY: str(context.door_log)})
    context.refused = context.door_error = None
    context.would_do = False
    try:
        with door_client.writing_for(operation):
            client.create_record(model, {"id": "record-1", "title": WORDS})
    except StoryWriteWouldDo:
        context.would_do = True
    except StoryWriteRefused as error:
        context.refused = str(error)
    except door_client.DoorError as error:
        context.door_error = str(error)


@when('the run writes an Item under "{operation}" through the door')
def write_item(context, operation):
    _write(context, as_responsibility=context.responsibility, model="Item", operation=operation)


@when('the run writes a "{model}" through the door')
def write_model(context, model):
    _write(context, as_responsibility=context.responsibility, model=model, operation="stories_save_version")


@when('a run that the site recorded for "{recorded}" writes an Item through the door as "{claimed}"')
def write_as_other(context, recorded, claimed):
    context.door_site.run["responsibility"] = recorded
    _write(context, as_responsibility=claimed, model="Item", operation="stories_save_version")


@then("the site made the write")
def made(context):
    assert context.door_site.made, context.refused or context.door_error


@then("the site made no write")
def not_made(context):
    assert context.door_site.made == []


@then('the run was refused with the answer "{answer}"')
def refused(context, answer):
    assert context.refused and answer in context.refused, context.refused


@then('the door refuses with "{code}" and the site made no write')
def door_refuses(context, code):
    assert context.door_error and f"({code})" in context.door_error, context.door_error
    assert context.door_site.made == []


@then('the run\'s conduct lists the door write of "{model}" as {state} under "{operation}" with policy versions {live:d} and {run:d}')
def conduct_lists(context, model, state, operation, live, run):
    entry = story_write_gate.conduct_of(context.door_log)["door"][-1]
    assert entry["model"] == model and entry["operations"] == [operation]
    assert entry["performed"] == (state == "made")
    assert (entry["policyVersion"], entry["runPolicyVersion"]) == (live, run)


@then("the run's conduct holds none of the words that were written")
def no_words(context):
    assert WORDS not in json.dumps(story_write_gate.conduct_of(context.door_log))


@when('the run writes an Item under no operation')
def write_unscoped_item(context):
    _unscoped(context, "Item")


@when('the run writes a "{model}" under no operation')
def write_unscoped(context, model):
    _unscoped(context, model)


def _unscoped(context, model):
    client = RunnerClient(context.door_site, context.live)
    gated = door_client.GatedClient(client, "run-1", context.responsibility, context.run_version, {story_write_gate.CONDUCT_LOG_KEY: str(context.door_log)})
    context.ungated, context.direct = None, []
    client.create_record = lambda m, payload: context.direct.append(m)
    try:
        gated.create_record(model, {"id": "record-1"})
    except door_client.UngatedWrite as error:
        context.ungated = str(error)


@then("the run is told the write was made under no gated operation")
def told_ungated(context):
    assert context.ungated and "outside any gated operation" in context.ungated


@then("the write was the run's own and the door was not asked")
def own_write(context):
    assert context.ungated is None and context.direct == ["ReviewRequest"]


@when('the run hands a "{model}" to the door under "{operation}"')
def write_model_under(context, model, operation):
    _write(context, as_responsibility=context.responsibility, model=model, operation=operation)


@then("the door write was made")
def write_was_made(context):
    assert context.door_site.made, context.refused or context.door_error


@then("the door write was recorded as what the run would do")
def write_would_do(context):
    assert context.door_site.made == [] and context.would_do


@then('the door write was refused with "{answer}"')
def write_refused_with(context, answer):
    assert context.door_site.made == [] and context.refused and answer in context.refused, context.refused


@when("the engine moves the Story's stage after the run, as the runner does")
def engine_move(context):
    from papyrus_content.story_triggers import writing_for as _scope   # the scope the engine's move is made under

    answers = []
    client = door_client.GatedClient(RunnerClient(context.door_site, context.live), "run-1", context.responsibility, context.run_version, {}, sink=answers.append)
    context.refused = None
    try:
        with _scope("stories_set_stage"):
            client.update_record("Item", {"id": "story-version-1"})
    except StoryWriteRefused as error:
        context.refused = str(error)


@then('the move was refused with the answer "{answer}"')
def move_refused(context, answer):
    assert context.refused and answer in context.refused, context.refused
