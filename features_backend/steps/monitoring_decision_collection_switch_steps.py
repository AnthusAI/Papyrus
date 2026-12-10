"""Steps for monitoring-decision-collection-switch.feature: the monitoring template, the pipeline's stack parameters and
the HN router config are read as data."""
from pathlib import Path
import json

from behave import given, then, when
import yaml

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "infra/monitoring/papyrus-monitoring.yaml"
COLLECTOR = {"DecisionReadyRule", "RouterCollectSchedule", "HeldRouterCollectSchedule"}
STATEFUL = {"AWS::Events::Rule", "AWS::Scheduler::Schedule"}


def load_template():
    class Loader(yaml.SafeLoader):
        pass

    def tag(loader, suffix, node):
        if isinstance(node, yaml.ScalarNode):
            return {suffix: loader.construct_scalar(node)}
        if isinstance(node, yaml.SequenceNode):
            return {suffix: loader.construct_sequence(node, deep=True)}
        return {suffix: loader.construct_mapping(node, deep=True)}

    Loader.add_multi_constructor("!", tag)
    return yaml.load(TEMPLATE.read_text(), Loader)


@given("the monitoring stack template with its parameters")
def step_template(context):
    context.template = load_template()


def state_of(context, logical_id):
    return context.template["Resources"][logical_id]["Properties"]["State"]


@then("the decision-ready rule's state is the DecisionCollectionState parameter")
def step_rule(context):
    assert context.template["Parameters"]["DecisionCollectionState"]["AllowedValues"] == ["ENABLED", "DISABLED"]
    assert state_of(context, "DecisionReadyRule") == {"Ref": "DecisionCollectionState"}


@then("the 2-minute collect schedule's state is the DecisionCollectionState parameter")
def step_collect(context):
    props = context.template["Resources"]["RouterCollectSchedule"]["Properties"]
    assert props["ScheduleExpression"] == "rate(2 minutes)"
    assert json.loads(props["Target"]["Input"])["task"] == "collect"
    assert props["State"] == {"Ref": "DecisionCollectionState"}


@then("every live monitor's 15-minute collect schedule's state is the DecisionCollectionState parameter")
def step_held_collect(context):
    props = context.template["Resources"]["HeldRouterCollectSchedule"]["Properties"]
    assert props["ScheduleExpression"] == "rate(15 minutes)"
    event = json.loads(props["Target"]["Input"])
    assert event == {"task": "collect", "allMonitors": True}
    assert props["State"] == {"Ref": "DecisionCollectionState"}


def operator(name):
    """The operator alert listener (features_backend/platform/operator-alerts.feature) runs whatever the monitors do."""
    return name.startswith("Operator")


@then("every other monitor schedule and rule in the stack has the ScheduleState parameter for its state")
def step_others(context):
    others = {name: r["Properties"].get("State") for name, r in context.template["Resources"].items()
              if r["Type"] in STATEFUL and name not in COLLECTOR and not operator(name)}
    assert others, "no schedules found"
    wrong = {name: state for name, state in others.items() if state != {"Ref": "ScheduleState"}}
    assert not wrong, wrong


@then("the operator alert listener's schedules keep their own states")
def step_operator(context):
    states = [r["Properties"].get("State") for name, r in context.template["Resources"].items()
              if r["Type"] in STATEFUL and operator(name)]
    assert states and all(state not in ({"Ref": "ScheduleState"}, {"Ref": "DecisionCollectionState"}) for state in states), states


@when("the release pipeline's parameters for the monitoring stack are read")
def step_pipeline(context):
    stacks = json.loads((ROOT / "infra/pipeline/stacks.json").read_text())
    context.parameters = next(s for s in stacks["stacks"] if s["name"] == "papyrus-monitoring")["parameters"]


@then("ScheduleState is ENABLED")
def step_schedules_on(context):
    assert context.parameters["ScheduleState"] == "ENABLED"


@then("DecisionCollectionState is ENABLED")
def step_collector_on(context):
    assert context.parameters["DecisionCollectionState"] == "ENABLED"


@when("the HN router config in the repository is validated")
def step_hn(context):
    context.hn = json.loads((ROOT / "infra/monitoring/router-config/hn.json").read_text())


@then("it asks the Cyclotron for its decisions")
def step_hn_cyclotron(context):
    assert context.hn.get("decisions") == "cyclotron", context.hn.get("decisions")
    assert context.hn["mode"] == "live" and context.hn["enabled"] is True and isinstance(context.hn.get("cyclotron"), dict)


@then("its decide posts are not held and reach back only 48 hours")
def step_hn_posts_recent(context):
    assert context.hn.get("holdDecisions") is False, context.hn.get("holdDecisions")
    assert context.hn.get("postSinceHours") == 48, context.hn.get("postSinceHours")
