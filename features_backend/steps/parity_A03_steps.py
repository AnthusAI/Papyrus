"""Steps for features_backend/references/parity-A03.feature: the reference curation verbs on a fake site, with the AWS libraries poisoned. No network, login or AWS."""
import json
import sys

from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, run_command
from papyrus_content.parity.A03_test import FakeSite, seeded_site
from papyrus_content.parity.audit import audit_captured

EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
LABEL_ARGUMENTS = {"reference": "ref-1", "category": "policy", "categorySet": "set-1", "note": "secret words"}


def _staff(site, through=None):
    staff = StaffReads(client=site)
    if through:
        staff.through = through
    return staff


def _poison_aws(context):
    context.poisoned = {name: sys.modules.get(name, False) for name in ("boto3", "botocore")}
    sys.modules["boto3"] = None
    sys.modules["botocore"] = None


def _restore_aws(context):
    for name, module in getattr(context, "poisoned", {}).items():
        if module is False:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module


@given("a curation site with an accepted Reference and a category")
def _(context):
    _poison_aws(context)
    context.add_cleanup(_restore_aws, context)
    context.site = seeded_site()


@given("a curation site with an accepted Reference and a label on it")
def _(context):
    _poison_aws(context)
    context.add_cleanup(_restore_aws, context)
    context.site = seeded_site()
    context.site.put("SemanticRelation", {"id": "rel-1", "predicate": "authoritative_label", "relationTypeKey": "authoritative_label", "subjectKind": "reference",
                                          "objectKind": "category", "subjectId": "ref-1", "objectId": "cat-1", "metadata": "{}"})


@when("an editor labels the Reference from the hosted tools")
def _(context):
    context.answer = run_command(EDITOR_PERSON, "references add-label", LABEL_ARGUMENTS, staff=_staff(context.site))


@when("an editor removes the label from the hosted tools")
def _(context):
    context.answer = run_command(EDITOR_PERSON, "references remove-label", {"relation": "rel-1"}, staff=_staff(context.site))


@when("an editor names four corpora to accept from")
def _(context):
    context.refusal = None
    try:
        run_command(EDITOR_PERSON, "references accept-linked", {"corpusKey": "a,b,c,d"}, staff=_staff(context.site))
    except InvalidArgument as error:
        context.refusal = error


@when("an agent labels the Reference for its editor")
def _(context):
    with audit_captured() as records:
        run_command(EDITOR_AGENT, "references add-label", LABEL_ARGUMENTS, staff=_staff(context.site))
    context.records = records


@then("one label is written and the command line lists the same label as the hosted tools")
def _(context):
    assert context.answer["exitCode"] == 0 and len(context.site.upserted) == 1
    arguments = {"reference": "ref-1"}
    hosted = run_command(EDITOR_PERSON, "references list-labels", arguments, staff=_staff(context.site))
    command_line = run_command(EDITOR_PERSON, "references list-labels", arguments, staff=_staff(context.site, through="cli"))
    assert hosted["text"] == command_line["text"] and "policy" in hosted["text"]


@then("the label is deleted from the caller's site")
def _(context):
    assert context.answer["exitCode"] == 0 and context.site.deleted == [("SemanticRelation", "rel-1")]


@then("the call is refused with a plain message and nothing is accepted")
def _(context):
    assert context.refusal is not None and "at most 3 corpora" in str(context.refusal) and context.site.mutations == []


@then("the record names the editor, the agent and the editor role and holds no argument value")
def _(context):
    (record,) = context.records
    assert record["person"] == "ed@example.test" and record["agentSubject"] == "agent-1" and record["role"] == "editor" and record["actorKind"] == "agent"
    assert "secret words" not in json.dumps(record)
