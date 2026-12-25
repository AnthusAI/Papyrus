"""Steps for features_backend/site/parity-A16.feature: the A16 verbs through run_command with a fake site that enforces the group rules. No network, login or AWS."""
import boto3
from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.parity.audit import AUDIT_SINKS

EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_PERSON = Principal("staff", "ada@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
VERB_WORDS = frozenset({"system config start-spime-history", "system config set-spime-mode", "system config set-publish-approval"})


class SiteThatEnforcesTheGroupRules:
    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self):
        self.rows = {}
        self.writes = []
        self.group = "admin"

    def get_record(self, model, record_id):
        return self.rows.get((model, record_id))

    def upsert(self, model, payload):
        if self.group != "admin":
            raise PermissionError("The site refuses the write.")
        self.rows.setdefault((model, payload["id"]), {}).update(payload)
        self.writes.append(payload["id"])
        return payload["id"]

    def create_record(self, model, payload):
        self.upsert(model, payload)

    def update_record(self, model, payload):
        self.upsert(model, payload)

    def update_record_if(self, model, payload, condition):
        self.upsert(model, payload)
        return True


def _refuse_aws(*args, **kwargs):
    raise AssertionError("A moved verb reached AWS.")


def _staff(context, *, admin, through=None):
    context.a16_client.group = "admin" if admin else "editor"
    staff = StaffReads(context.a16_client)
    staff.site_admin = admin
    staff.available_commands = VERB_WORDS
    if through:
        staff.through = through
    return staff


def _run(context, principal, words, *, admin, through=None, **arguments):
    context.a16_refusal = None
    try:
        return run_command(principal, words, arguments, staff=_staff(context, admin=admin, through=through))
    except (ToolForbidden, InvalidArgument) as error:
        context.a16_refusal = str(error)


@given("an A16 site that enforces the group rules")
def step_site(context):
    context.a16_client = SiteThatEnforcesTheGroupRules()
    context.a16_records = []
    original = {name: getattr(boto3, name) for name in ("client", "resource", "Session")}
    for name in original:
        setattr(boto3, name, _refuse_aws)
    AUDIT_SINKS.append(context.a16_records.append)
    context.add_cleanup(lambda: [setattr(boto3, name, value) for name, value in original.items()])
    context.add_cleanup(lambda: AUDIT_SINKS.remove(context.a16_records.append) if context.a16_records.append in AUDIT_SINKS else None)


@when('an A16 admin sets publish approval to "{approval}" from the command line and from the hosted tools')
def step_both(context, approval):
    context.a16_answers = []
    for through in ("cli", None):
        context.a16_client.rows.clear()
        context.a16_answers.append(_run(context, ADMIN_PERSON, "system config set-publish-approval", admin=True, through=through, approval=approval))


@when('an A16 admin sets publish approval to "{approval}" from the hosted tools')
def step_admin_hosted(context, approval):
    context.a16_answer = _run(context, ADMIN_PERSON, "system config set-publish-approval", admin=True, approval=approval)


@when('an A16 editor sets publish approval to "{approval}" from the hosted tools')
def step_editor_hosted(context, approval):
    context.a16_answer = _run(context, EDITOR_PERSON, "system config set-publish-approval", admin=False, approval=approval)


@when('an A16 admin agent sets publish approval to "{approval}" quoting an instruction')
def step_agent(context, approval):
    context.a16_answer = _run(context, ADMIN_AGENT, "system config set-publish-approval", admin=True, approval=approval, onInstructionOf="Ada", quote="change it")


@when('an A16 admin sets the story history mode to "{mode}" from the hosted tools')
def step_mode(context, mode):
    context.a16_answer = _run(context, ADMIN_PERSON, "system config set-spime-mode", admin=True, mode=mode)


@then('both A16 answers are the same and end with "{line}"')
def step_same(context, line):
    first, second = context.a16_answers
    assert first == second and first["text"].rstrip("\n").endswith(line), context.a16_answers


@then('the A16 site stores the approval "{approval}" set by "{person}"')
def step_stored(context, approval, person):
    import json

    stored = json.loads(context.a16_client.rows[("EditorialCheckSettings", "publish-gate")]["settings"])
    assert stored["approval"] == approval and stored["updatedBy"] == person, stored


@then("the A16 call is refused as a verb for the admin group")
def step_admin_refused(context):
    assert context.a16_refusal and "admin group" in context.a16_refusal


@then("the A16 site has no write")
def step_no_write(context):
    assert context.a16_client.writes == []


@then("the A16 call is refused as a decision only a person makes")
def step_person_only(context):
    assert context.a16_refusal and "only a person" in context.a16_refusal


@then('the A16 audit record names "{person}" with the approval going from "{before}" to "{after}"')
def step_audit(context, person, before, after):
    changed = [record for record in context.a16_records if record.get("outcome") == "changed"]
    assert changed and changed[0]["person"] == person and (changed[0]["approvalBefore"], changed[0]["approvalAfter"]) == (before, after), context.a16_records


@then('the A16 answer starts with "{text}"')
def step_starts(context, text):
    assert context.a16_answer["text"].startswith(text), context.a16_answer
