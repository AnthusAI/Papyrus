"""Steps for features_backend/references/parity-a04.feature: the A04 verbs on a fake signed-in site. No network, login or AWS."""
import json
import types

from behave import given, then, when

from papyrus_content.command_registry import BY_PATH, PARITY
from papyrus_content.command_runner import Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.parity.A04 import LEAST_ROLE_OF_VERB

PERSON = Principal("staff", "ed@example.test")
REFERENCES = [{"id": "r1", "title": "One", "sourceUrl": "https://example.test/a", "curationStatus": "accepted"},
              {"id": "r2", "title": "One", "sourceUrl": "https://example.test/a", "curationStatus": "pending"}]


class Site:
    tenant_id = None

    def __init__(self):
        self.mutations = []

    def list_records(self, model):
        return list(REFERENCES) if model == "Reference" else []

    def graphql(self, query, variables):
        self.mutations.append(variables)
        return {"reviewReferenceCuration": {"ok": True, "action": variables["action"], "referenceId": variables["referenceId"], "status": "accepted", "reasonCode": None}}


def _staff(context, through):
    class FeatureStaff(StaffReads):
        available_commands = frozenset(LEAST_ROLE_OF_VERB)

    staff = FeatureStaff(client=context.site)
    staff.site_admin = False
    staff.through = through
    return staff


def _verb(words):
    return next(verb for verb in PARITY.grammar if verb.words == words)


@given("a signed-in editor on a site with two References that share an address")
def step_site(context):
    context.site = Site()


@when('the A04 editor runs "{words}" from the command line and from the hosted tool')
def step_both(context, words):
    arguments = {"format": "json", "skipTextHashes": True}
    context.answers = [run_command(PERSON, _verb(words), arguments, staff=_staff(context, through)) for through in ("cli", "hosted")]


@then("both answers are the same and count two References")
def step_same(context):
    first, second = context.answers
    assert first["text"] == second["text"] and json.loads(first["text"])["references"] == 2


@when('the A04 editor tries "{words}" on the hosted tool')
def step_admin_verb(context, words):
    context.refusal = None
    try:
        run_command(PERSON, _verb(words), {"corpusKey": "main", "dryRun": True}, staff=_staff(context, "hosted"))
    except ToolForbidden as error:
        context.refusal = str(error)


@then("the A04 call is refused as for the admin group")
def step_refused(context):
    assert context.refusal and "admin group" in context.refusal


@when('the editor accepts the Reference "{reference}" on the hosted tool')
def step_review(context, reference):
    context.answer = run_command(PERSON, _verb("references review-curation"), {"reference": reference, "action": "accept"}, staff=_staff(context, "hosted"))


@then("the site's own review mutation received the accept")
def step_mutation(context):
    assert context.site.mutations and context.site.mutations[0]["action"] == "accept" and context.answer["exitCode"] == 0
