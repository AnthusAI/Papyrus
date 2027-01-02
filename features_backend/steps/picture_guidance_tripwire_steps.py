"""Steps for features_backend/guidance/picture-guidance-tripwire.feature: an agent's picture writes on the papyrus tools, with the site's records faked."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.tool_session import call_tool
from papyrus_content import command_runner
from papyrus_content.hints import tripwire
from papyrus_content.hosted_commands import hosted_commands

BODY = "The text of the Story."
FIGURE_LINE = '\n\n::image{src="assets/4f099da1/flow.png" srcDark="assets/4f099da1/flow.dark.png" alt="A flow" caption="The flow."}\n'


def _patch(context, target, name, value):
    started = patch.object(target, name, value)
    started.start()
    context.add_cleanup(started.stop)


@given("a site whose figure rules are at version {rules:d}, whose design system is at version {design:d} and whose image guidelines are at version {image:d}")
def site(context, rules, design, image):
    context.site_guidance = tripwire.SiteGuidance(rules, design, image)
    _patch(context, tripwire, "site_guidance", lambda client: context.site_guidance)
    _patch(context, tripwire, "required", lambda staff: getattr(context, "receipt_required", False))
    context.writes = []

    def save(self, principal, **arguments):
        context.writes.append(("save", arguments))
        return {"lineageId": arguments["lineageId"], "versionId": "story-1-v4", "versionNumber": 4, "warnings": []}

    def apply(self, principal, **arguments):
        context.writes.append(("apply", arguments))
        return {"ok": True, "op": "image_apply", "result": {"versionId": "story-1-v4"}, "warnings": []}

    for name, value in (("story_save_revision", save), ("story_save_revision_from_files", save), ("image_apply", apply)):
        _patch(context, command_runner.StaffReads, name, value)


@given('a Story "{story}" filed in the section "{section}"')
def story(context, story, section):
    row = {"id": f"{story}-v3", "lineageId": story, "versionNumber": 3, "versionState": "current", "section": section, "bodyMarkus": BODY, "metadata": "{}"}
    _patch(context, command_runner.StaffReads, "_story_versions", lambda self, lineage: [dict(row)] if lineage == story else [])


@given("a site that stores no figure rules of its own, no design system and no image guidelines")
def no_guidance(context):
    context.site_guidance = tripwire.SiteGuidance(None, None, None)


@given('the site\'s setting "requireGuidanceReceipt" is on')
def required_on(context):
    context.receipt_required = True


def _send(context, command, body=None, *, agent=True, receipts=()):
    staff = command_runner.StaffReads(object())
    staff.available_commands = hosted_commands({"PAPYRUS_MCP_STORY_DRAFT_ENABLED": "true"}, tenant=None, single_publication=True) | {"stories save-revision-from-files"}
    argv = [*command, *(word for receipt in receipts for word in ("--guidance", receipt))]
    tool = "papyrus_write"
    context.envelope = call_tool(command_runner.Principal("staff", "someone", is_agent=agent), tool, {"argv": argv, **({"body": body} if body is not None else {})}, staff=staff)
    context.found = context.envelope.get("hints", [])


def _save(context, adds: bool, *, agent=True, receipts=()):
    _send(context, ["stories", "save-revision", "story-1", "--version-id", "story-1-v3", "--reason", "Add the figure"], BODY + (FIGURE_LINE if adds else " More."),
          agent=agent, receipts=receipts)


@when('an agent saves a new version of "story-1" that adds a figure, with no guidance receipt')
def save_no_receipt(context):
    _save(context, True)


@when('a person saves a new version of "story-1" that adds a figure, with no guidance receipt')
def person_save(context):
    _save(context, True, agent=False)


@when('an agent saves a new version of "story-1" that adds a figure, quoting "{receipt}"')
def save_quoting(context, receipt):
    _save(context, True, receipts=(receipt,))


@when('an agent saves a new version of "story-1" that changes only its text, with no guidance receipt')
def save_text(context):
    _save(context, False)


def _apply(context, receipts=()):
    _send(context, ["images", "apply", "candidate-1", "--story", "story-1", "--use", "cover", "--alt", "A cabinet", "--version-id", "story-1-v3"], receipts=receipts)


@when('an agent applies a candidate to "story-1" as its cover, with no guidance receipt')
def apply_no_receipt(context):
    _apply(context)


@when('an agent applies a candidate to "story-1" as its cover, quoting "{receipt}"')
def apply_quoting(context, receipt):
    _apply(context, (receipt,))


@given('a pictures folder whose figure record carries the receipt "{receipt}"')
def pictures_folder(context, receipt):
    folder = Path(tempfile.mkdtemp())
    (folder / "flow.png").write_bytes(b"png")
    (folder / "flow.figure.json").write_text(json.dumps({"slug": "flow", "guidance": receipt}))
    context.pictures = folder


@when('an agent saves the pictures folder into "story-1" with no guidance flag')
def save_folder(context):
    staff = command_runner.StaffReads(object())
    staff.available_commands = hosted_commands({"PAPYRUS_MCP_STORY_DRAFT_ENABLED": "true"}, tenant=None, single_publication=True) | {"stories save-revision-from-files"}
    result = command_runner.run_command(command_runner.Principal("staff", "someone", is_agent=True), "stories save-revision-from-files",
                                        {"lineageId": "story-1", "expectedCurrentVersionId": "story-1-v3", "body": BODY + FIGURE_LINE, "reason": "Add the figure",
                                         "images": str(context.pictures)}, staff=staff)
    context.envelope = {"ok": True, "result": result}
    context.found = []


def _warnings(context):
    result = context.envelope.get("result") or {}
    return [item.get("code") if isinstance(item, dict) else item for item in result.get("warnings") or []]


@then("the write was made")
def write_made(context):
    assert context.envelope["ok"] is True and context.writes, context.envelope


@then('the answer\'s warnings include "{code}"')
def warns(context, code):
    assert code in _warnings(context), context.envelope


@then('the write was made with no "{code}" warning and no required hint')
def quiet(context, code):
    assert context.envelope["ok"] is True and code not in _warnings(context), context.envelope
    assert not [hint for hint in context.found if hint["kind"] == "required"], context.found


@then('the hosted tool refuses the write with "{code}"')
def refused(context, code):
    assert context.envelope["ok"] is False and context.envelope["error"]["code"] == code, context.envelope


@then('the refusal carries a hint "{hint_id}" of kind "{kind}"')
def refusal_hint(context, hint_id, kind):
    assert [hint for hint in context.envelope.get("hints", []) if hint["id"] == hint_id and hint["kind"] == kind], context.envelope


@then('"story-1" has no new version')
def no_version(context):
    assert context.writes == [], context.writes
