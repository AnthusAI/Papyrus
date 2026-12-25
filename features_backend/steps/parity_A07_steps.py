"""Steps for features_backend/knowledge/parity-A07.feature: the section seed and doctrine verbs on a fake site. No network, login or AWS."""
import sys
import types

from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.parity.A07_test import DOCTRINE_SEED, MISSION_MARKDOWN, SECTIONS_SEED, FakeSite
from papyrus_content.parity.audit import audit_captured

ADMIN_PERSON = Principal("staff", "ada@example.test")
AGENT = Principal("staff", "agent-7", is_agent=True, delegated_by="ada@example.test")
SEEDS = {"knowledge sections import-from-file": SECTIONS_SEED, "knowledge doctrine import-from-file": DOCTRINE_SEED, "knowledge doctrine update": MISSION_MARKDOWN}


class Poisoned(types.ModuleType):
    def __getattr__(self, name):
        raise AssertionError("A07 verbs must not reach AWS.")


def _staff(site, *, admin, through=None):
    staff = StaffReads(client=site)
    staff.site_admin, staff.through = admin, through
    return staff


@given("a fake site with no sections and AWS poisoned")
def step_site(context):
    context.site = FakeSite()
    context.answers = []
    context.saved_boto3 = sys.modules.get("boto3")
    sys.modules["boto3"] = Poisoned("boto3")
    context.add_cleanup(lambda: sys.modules.__setitem__("boto3", context.saved_boto3) if context.saved_boto3 else sys.modules.pop("boto3", None))


@when('an admin person runs "{words}" with the seed text')
def step_admin_run(context, words):
    context.answers.append(run_command(ADMIN_PERSON, words, {"body": SEEDS[words]}, staff=_staff(context.site, admin=True)))


@when('an admin person runs "{words}" on the hosted tools with the seed text on another fake site')
def step_hosted_run(context, words):
    context.answers.append(run_command(ADMIN_PERSON, words, {"body": SEEDS[words]}, staff=_staff(FakeSite(), admin=True)))


@when('an admin person runs "{words}" from the command line with a seed file')
def step_cli_run(context, words):
    import os
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".yml", delete=False, encoding="utf-8") as seed:
        seed.write(SEEDS[words])
    context.add_cleanup(os.unlink, seed.name)
    staff = _staff(context.site, admin=True, through="cli")
    staff.local_inputs = {"config": seed.name}
    context.answers.append(run_command(ADMIN_PERSON, words, {}, staff=staff))


@when('an editor person runs "{words}"')
def step_editor_run(context, words):
    arguments = {"body": SEEDS[words], **({"kind": "mission"} if words.endswith("update") else {})}
    try:
        run_command(ADMIN_PERSON, words, arguments, staff=_staff(context.site, admin=False))
        context.refusal = None
    except ToolForbidden as refusal:
        context.refusal = str(refusal)


@when("an agent of an admin person updates the mission quoting an instruction")
def step_agent_run(context):
    arguments = {"kind": "mission", "body": MISSION_MARKDOWN, "onInstructionOf": "Ada", "quote": "set the mission"}
    with audit_captured() as records:
        run_command(AGENT, "knowledge doctrine update", arguments, staff=_staff(context.site, admin=True))
    context.record = records[-1]


@then("the first answer reports one section created")
def step_first(context):
    assert "create=1" in context.answers[0]["text"], context.answers[0]


@then("the second answer reports one section already present")
def step_second(context):
    assert "create=0" in context.answers[1]["text"] and "noop=1" in context.answers[1]["text"], context.answers[1]


@then("both answers are the same apart from the run name")
def step_same(context):
    first, second = (answer["text"].replace("\n", "|") for answer in context.answers)
    strip = lambda text: "|".join(line for line in text.split("|") if not line.startswith("Run:"))
    assert strip(first) == strip(second), (first, second)


@then("the A07 call is refused as for the admin group")
def step_refused(context):
    assert context.refusal and "admin group" in context.refusal


@then("nothing was written to the fake site")
def step_nothing(context):
    assert not context.site.rows


@then("the record names the person, the agent and the instruction")
def step_record(context):
    record = context.record
    assert record["person"] == "ada@example.test" and record["agentSubject"] == "agent-7" and record["onInstructionOf"] == "Ada", record
