
from behave import given, then, when

from papyrus_content import agent_listeners
from papyrus_content.agent_definitions import definition, release


class AutomationsOfOneSite:
    def __init__(self):
        self.rows = {}
        self.tenant_id = None

    def list_row_owners(self, model, **ignored):
        return [{"id": row["id"], "tenantId": row.get("tenantId")} for row in self.rows.values()]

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
    ids, context.unregistered_definitions = release.registered_automation_ids(context.automations_of_site.list_tenant_rows("Automation", ""), definitions)
    context.listener_index = agent_listeners.build([item for item in definitions if item.id in ids], ids)


def _agents(context):
    return {entry["agent"] for entries in context.listener_index["changes"].values() for entry in entries}


@then('the index lists "{name}" as an agent')
def step_lists(context, name):
    assert name in _agents(context)


@then('the index does not list "{name}" as an agent')
def step_not_lists(context, name):
    assert name not in _agents(context)


@then("every definition is reported as not registered yet")
def step_unregistered(context):
    assert context.unregistered_definitions and not _agents(context)
