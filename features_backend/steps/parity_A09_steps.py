"""Steps for features_backend/ideas/parity-A09.feature: the edition verbs moved by work item A09, with a fake site client and AWS made unreachable."""
import os
import types

from behave import given, then, when

from papyrus_content import command_registry
from papyrus_content.command_runner import InvalidArgument, Principal, ToolForbidden
from papyrus_content.parity.audit import audit_captured

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
SECTION_ROW = {"id": "general", "displayName": "General", "title": "General", "assignmentGuidance": "Cover the general news.", "enabled": True}


class SiteClient:
    def __init__(self):
        self.name, self.tenant_id = "alice", None
        self.queries, self.upserts, self.deleted, self.records = [], [], [], {}

    def graphql(self, query, variables=None):
        self.queries.append(query)
        if "listNewsroomSections" in query:
            return {"listNewsroomSections": {"items": [SECTION_ROW], "nextToken": None}}
        return {}

    def safe_list_records(self, model):
        return list(self.records.get(model, []))

    list_records = safe_list_records

    def upsert(self, model, record):
        self.upserts.append((model, record))

    def delete_record(self, model, record_id):
        self.deleted.append((model, record_id))


def _handler(words):
    verb = next(verb for verb in command_registry.GRAMMAR if verb.words == words)
    return command_registry.PARITY.handlers[verb.command.handler]


def _staff(context):
    return types.SimpleNamespace(client=context.site_client, site_admin=context.is_admin, through="hosted", local_inputs={})


def _sign_in(context, *, admin):
    import boto3

    def refuse(*args, **kwargs):
        raise AssertionError("a moved edition tool reached AWS")

    originals = (boto3.client, boto3.resource, os.environ.get("PAPYRUS_EDITIONS_ENABLED"))
    boto3.client = boto3.resource = refuse
    os.environ["PAPYRUS_EDITIONS_ENABLED"] = "true"

    def restore():
        boto3.client, boto3.resource = originals[0], originals[1]
        if originals[2] is None:
            os.environ.pop("PAPYRUS_EDITIONS_ENABLED", None)
        else:
            os.environ["PAPYRUS_EDITIONS_ENABLED"] = originals[2]

    context.add_cleanup(restore)
    context.site_client, context.is_admin, context.refusal, context.answer, context.records = SiteClient(), admin, None, None, []


def _purge(context, principal, **arguments):
    with audit_captured() as records:
        try:
            context.answer = _handler("editions purge")(_staff(context), principal, mode="edition-only", all=True, **arguments)
        except (ToolForbidden, InvalidArgument) as error:
            context.refusal = str(error)
    context.records = records


@given("an A09 signed-in editor on a site that cannot reach AWS")
def step_editor(context):
    _sign_in(context, admin=False)


@given("an A09 signed-in admin on a site that cannot reach AWS")
def step_admin(context):
    _sign_in(context, admin=True)


@given('the A09 site holds the edition "{day}"')
def step_edition(context, day):
    context.site_client.records["Edition"] = [{"id": "e1", "lineageId": "ed-1", "slug": day, "editionDate": day}]


@when('the A09 editor plans the edition of "{day}"')
def step_plan(context, day):
    context.answer = _handler("editions plan")(_staff(context), EDITOR_PERSON, date=day, sectionBudgets="general:1")


@then("the A09 answer succeeds and is a dry run plan")
def step_planned(context):
    assert context.answer["exitCode"] == 0 and "edition-planning\tmode\tdry-run" in context.answer["text"]


@then("the A09 site was read on the editor's own client and nothing was written")
def step_read_only(context):
    assert context.site_client.queries and context.site_client.upserts == []


@when("the A09 editor purges every edition")
def step_editor_purges(context):
    _purge(context, EDITOR_PERSON)


@then("the A09 call is refused as for the site's admin group")
def step_admin_refusal(context):
    assert context.refusal and "is for the site's admin group" in context.refusal


@then('the A09 record of who acted names the person "{person}" as refused')
def step_refused_record(context, person):
    assert context.records[-1]["person"] == person and context.records[-1]["outcome"] == "refused"


@when("the A09 admin purges every edition without confirming")
def step_unconfirmed(context):
    _purge(context, EDITOR_PERSON)


@then("the A09 answer says the purge was skipped and no edition was deleted")
def step_skipped(context):
    assert "apply\tskipped" in context.answer["text"] and context.site_client.deleted == []


@when("the A09 admin purges every edition and confirms")
def step_confirmed(context):
    _purge(context, EDITOR_PERSON, confirm=True)


@then("the A09 edition was deleted")
def step_deleted(context):
    assert context.site_client.deleted == [("Edition", "e1")]


@when('the A09 admin\'s agent purges every edition on the instruction of "{who}" quoting "{quote}"')
def step_agent_purges(context, who, quote):
    _purge(context, ADMIN_AGENT, onInstructionOf=who, quote=quote)


@then('the A09 record of who acted names the agent "{agent}" for the person "{person}" on the instruction of "{who}"')
def step_agent_record(context, agent, person, who):
    record = context.records[-1]
    assert (record["agentSubject"], record["person"], record["onInstructionOf"], record["outcome"]) == (agent, person, who, "done")


@when("the A09 admin's agent purges every edition without an instruction")
def step_agent_without(context):
    _purge(context, ADMIN_AGENT)


@then("the A09 call is refused for want of an instruction")
def step_no_instruction(context):
    assert context.refusal and "--on-instruction-of and --quote" in context.refusal
