"""Steps for features_backend/guidelines/parity-a10.feature: the A10 verbs through run_command with a fake site that enforces the group rules. No network, login or AWS."""
import json

import boto3
from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
VERB_WORDS = frozenset({"guidelines show-policy-pack", "guidelines list-policies", "guidelines export-policies", "guidelines import-style-profile",
                        "guidelines import-starter-policies", "guidelines ensure-default-policies", "guidelines add-policies"})


class SiteThatEnforcesTheGroupRules:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self):
        self.policies = {}
        self.admin = False

    def graphql(self, query, variables=None):
        if "listEditorialPolicies" in query:
            return {"listEditorialPolicies": {"items": list(self.policies.values()), "nextToken": None}}
        if "getEditorialCheckSettings" in query:
            return {"getEditorialCheckSettings": None}
        if "mutation" in query:
            row = variables["input"]
            if "EditorialPolicy" in query:
                self.policies[row["id"]] = {**self.policies.get(row["id"], {}), "tenantId": None, **row}
            return {"written": {"id": row["id"]}}
        raise AssertionError(f"Unexpected site query: {query[:80]}")


def _staff(context, *, admin, through=None):
    staff = StaffReads(context.a10_site)
    staff.site_admin = admin
    staff.available_commands = VERB_WORDS
    if through:
        staff.through = through
    return staff


def _refuse_aws(*args, **kwargs):
    raise AssertionError("A moved verb reached AWS.")


def _run(context, principal, words, *, admin, through=None, **arguments):
    context.a10_refusal = None
    context.a10_site.admin = admin
    try:
        return run_command(principal, words, arguments, staff=_staff(context, admin=admin, through=through))
    except (ToolForbidden, InvalidArgument) as error:
        context.a10_refusal = str(error)


@given("an A10 site whose admin group writes editorial policies")
def step_site(context):
    context.a10_site = SiteThatEnforcesTheGroupRules()
    original = {name: getattr(boto3, name) for name in ("client", "resource", "Session")}
    for name in original:
        setattr(boto3, name, _refuse_aws)
    context.add_cleanup(lambda: [setattr(boto3, name, value) for name, value in original.items()])


@when('an A10 admin imports the starter pack "{name}"')
def step_admin_import(context, name):
    context.a10_answer = _run(context, ADMIN_PERSON, "guidelines import-starter-policies", admin=True, name=name)


@when('an A10 editor imports the starter pack "{name}" from the hosted tools')
def step_editor_import(context, name):
    context.a10_answer = _run(context, EDITOR_PERSON, "guidelines import-starter-policies", admin=False, name=name)


@when('an A10 agent of an admin imports the starter pack "{name}" without quoting an instruction')
def step_agent_import(context, name):
    context.a10_answer = _run(context, ADMIN_AGENT, "guidelines import-starter-policies", admin=True, name=name)


@when("an A10 editor lists the policies from the command line and from the hosted tools")
def step_list_both(context):
    context.a10_answers = [_run(context, EDITOR_PERSON, "guidelines list-policies", admin=False, through=through, json=True) for through in ("cli", None)]


@when('an A10 admin imports a style profile that avoids "{word}"')
def step_profile(context, word):
    profile = json.dumps({"publicationKey": "anthus", "lexicon": {"avoid": [word]}})
    context.a10_answer = _run(context, ADMIN_PERSON, "guidelines import-style-profile", admin=True, profileText=profile)


@when("an A10 editor exports the policies from the hosted tools")
def step_export(context):
    context.a10_answer = _run(context, EDITOR_PERSON, "guidelines export-policies", admin=False)


@then('both A10 answers are the same and name "{key}" policies')
def step_same(context, key):
    first, second = context.a10_answers
    assert first == second and first["json"], context.a10_answers
    assert len(first["json"]) == len(context.a10_site.policies)
    assert all(row["source"] == f"starter:{key}" for row in first["json"])


@then("the A10 call is refused as a verb for the admin group")
def step_refused_admin(context):
    assert context.a10_refusal and "admin" in context.a10_refusal, context.a10_refusal


@then("the A10 call is refused as missing the instruction it followed")
def step_refused_instruction(context):
    assert context.a10_refusal and "on-instruction-of" in context.a10_refusal, context.a10_refusal


@then("the A10 site holds no policy")
def step_no_policy(context):
    assert not context.a10_site.policies


@then('the A10 export is a policy pack that holds the "{policy}" policy')
def step_export_holds(context, policy):
    pack = json.loads(context.a10_answer["file"])
    assert any(row.get("id") == policy for row in pack["policies"]), pack["policies"]
