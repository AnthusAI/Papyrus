
from behave import given, then, when

from papyrus_content import agent_listeners
from papyrus_content.agent_definitions import definition, release


class AutomationsOfOneSite:
    def __init__(self):
        self.rows = {}

    def list_tenant_rows(self, model, fields):
        return list(self.rows.values())

    def get_record(self, model, record_id):
        return self.rows.get(record_id)

    def create_record(self, model, payload):
        self.rows[payload["id"]] = dict(payload)

    def update_record(self, model, payload):
        self.rows[payload["id"]] = {**self.rows[payload["id"]], **payload}


@given('a site whose rating automation is named "{name}" and adopted as the rate responsibility')
def step_adopted_rating_automation(context, name):
    context.automations_of_site = AutomationsOfOneSite()
    context.automations_of_site.rows[name] = {"id": name, "title": "Rating", "enabled": True, "trigger": {"kind": "event", "config": {}}, "procedureKey": "story.rate",
                                              "responsibility": "rate"}


@given("a site with no automations")
def step_no_automations(context):
    context.automations_of_site = AutomationsOfOneSite()


@given("the site's definitions are applied")
def step_apply(context):
    definitions = release.load(None, definition.CORE_DIRECTORY)
    release.apply_release(context.automations_of_site, definitions, release.known_procedures(None), apply=True)


@when("the site's listener index is built from the registered automations")
def step_build(context):
    definitions = release.load(None, definition.CORE_DIRECTORY)
    context.listener_refusal = None
    try:
        ids = release.registered_automation_ids(context.automations_of_site.list_tenant_rows("Automation", ""), definitions)
        context.listener_index = agent_listeners.build(definitions, ids)
    except release.ReleaseError as error:
        context.listener_refusal = str(error)


def _agents(context):
    return {entry["agent"] for entries in context.listener_index["changes"].values() for entry in entries}


@then('the index lists "{name}" as an agent')
def step_lists(context, name):
    assert name in _agents(context)


@then('the index does not list "{name}" as an agent')
def step_not_lists(context, name):
    assert name not in _agents(context)


@then("the build is refused and says to apply the definitions first")
def step_refused(context):
    assert context.listener_refusal and "Apply the definitions first" in context.listener_refusal
