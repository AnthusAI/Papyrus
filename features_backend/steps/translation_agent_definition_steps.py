"""The translation agent's definition and where the deploy registers it (features_backend/agents/translation-agent-definition.feature). No network."""
from __future__ import annotations

from behave import given, then

from agent_definition_steps import _folder, _read, _write  # noqa: E402  (behave puts the steps folder on the path)
from agent_definitions_on_release_steps import _fresh, _row, _seed  # noqa: E402

from papyrus_content import agent_listeners  # noqa: E402
from papyrus_content.agent_policy.set_rung import ceiling_of  # noqa: E402


@then('the definition "{name}" runs the procedure "{procedure}" on the tier "{tier}"')
def step_procedure_tier(context, name, procedure, tier):
    data = context.loaded.get(name).data
    assert (data["procedure"], data["tier"]) == (procedure, tier), data


@then('the definition "{name}" is started by the dispatcher "{dispatcher}"')
def step_dispatched(context, name, dispatcher):
    assert context.loaded.get(name).data["wakes"] == {"dispatcher": dispatcher}, context.loaded.get(name).data["wakes"]


@given('the definition "{name}" is started by the dispatcher "{dispatcher}"')
def step_set_dispatcher(context, name, dispatcher):
    directory = _folder(context, "core")
    data = _read(directory, name)
    data["wakes"] = {"dispatcher": dispatcher}
    _write(directory, name, data)


@then('the listener index built from the core definitions names "{name}" for no change')
def step_no_listener(context, name):
    index = agent_listeners.build(context.loaded.definitions)
    named = [change for change, entries in index["changes"].items() if any(entry["agent"] == name for entry in entries)]
    assert named == [], named


@then('the definition "{name}" names no schedule')
def step_no_schedule(context, name):
    assert "schedule" not in context.loaded.get(name).data["wakes"]


@then('the highest rung the definition "{name}" uses is "{rung}"')
def step_ceiling(context, name, rung):
    assert ceiling_of(context.loaded.get(name)) == rung


@given('a site with the automation "{automation_id}" that runs the procedure "{procedure}" and is adopted as "{responsibility}"')
def step_adopted_site_automation(context, automation_id, procedure, responsibility):
    _fresh(context)
    _seed(context, automation_id, procedure=procedure, responsibility=responsibility)


@given('the site also has the automation "{automation_id}" adopted as "{responsibility}"')
def step_second_adopted(context, automation_id, responsibility):
    _seed(context, automation_id, procedure=automation_id, responsibility=responsibility)


@then('no automation "{automation_id}" was created')
def step_not_created(context, automation_id):
    assert automation_id not in context.site.rows, sorted(context.site.rows)


@then('the deploy reports "{definition_id}" landing on the automation "{automation_id}"')
def step_landing(context, definition_id, automation_id):
    assert context.error is None, context.error
    assert context.landed.get(definition_id) == automation_id, context.landed


@then('the automation "{automation_id}" still runs the procedure "{procedure}" and is enabled')
def step_still_runs(context, automation_id, procedure):
    record = _row(context, automation_id)
    assert (record["procedureKey"], record["enabled"]) == (procedure, True), record


@then('the deploy stops naming "{names}"')
def step_stops_naming(context, names):
    assert context.error is not None and names in str(context.error), context.error
