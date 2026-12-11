"""Steps for features_backend/guidance/guidance-receipts.feature: receipts on the guidance reads and --guidance on a picture write, with the site faked."""
from __future__ import annotations

import io
import json
import shlex
import tempfile
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.design_system_index import DesignSystemIndex
from features_backend.fixtures.tool_session import call_tool
from papyrus_content import command_runner, grammar_cli
from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_grammar import usage_line
from papyrus_content.figures.figures_test import METADATA, SOURCE
from papyrus_content.hosted_commands import hosted_commands


def _patch(context, target, name, value):
    started = patch.object(target, name, value)
    started.start()
    context.add_cleanup(started.stop)


@given("a site whose figure rules are at version {rules:d} and whose design system is at version {design:d}")
def site(context, rules, design):
    from papyrus_content.figures import design_system_cli
    from papyrus_content.figures.neutral import neutral_design_system
    from papyrus_content.guidelines import figure_rules

    context.client = DesignSystemIndex(design)
    _patch(context, figure_rules, "figure_rules", lambda client, packaged, guidelines=None: {"text": packaged, "source": "site", "reference": {"versionNumber": rules}})
    _patch(context, command_runner.StaffReads, "_design_system", lambda self, neutral: neutral_design_system())   # the check's drawing rules; the version comes from the index
    _patch(context, design_system_cli, "read_stored", lambda opened, version: object())
    _patch(context, design_system_cli, "describe_stored", lambda stored, guide=False: {"version": design, "files": []})


def _cli(context, words: list[str], body: str | None = None):
    args = list(words)
    if body is not None:
        path = tempfile.mkdtemp() + "/figure.svg"
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body)
        args += ["--body-file", path]
    out, err = io.StringIO(), io.StringIO()
    context.status = grammar_cli.run(args, client=context.client, out=out, err=err)
    context.out, context.err = out.getvalue(), err.getvalue()


@when('an agent reads "{command}" on the command line as JSON')
def run_json(context, command):
    _cli(context, [*shlex.split(command), "--json"])
    context.envelope = json.loads(context.out)


@when('an agent reads "{command}" with a figure that passes, on the command line as JSON')
def run_check(context, command):
    _cli(context, [*shlex.split(command), "--metadata", json.dumps(METADATA), "--json"], body=SOURCE)
    context.envelope = json.loads(context.out)


@then('the result\'s receipt is "{receipt}"')
def receipt_is(context, receipt):
    assert context.envelope["ok"] is True and context.envelope["result"]["receipt"] == receipt, context.envelope


@given('image guidelines at version {version:d} with the image type "{image_type}" and the section "{section}"')
def image_guidelines(context, version, image_type, section):
    from papyrus_content.images.profile_fakes import FakeBackend, profile_copy
    from papyrus_content.images.profile_handlers import with_client

    backend = FakeBackend("ours", profile=profile_copy())
    backend.add_section(section)
    assert image_type in profile_copy()["imageTypes"]
    context.image_backend = backend
    _patch(context, command_runner.StaffReads, "_bound", lambda self: with_client(backend, files=backend.document_files))


@when('the visual style is resolved for the section "{section}", the use "{use}" and the image type "{image_type}"')
def resolve_style(context, section, use, image_type):
    staff = command_runner.StaffReads(context.image_backend)
    result = command_runner.run_command(command_runner.Principal("staff", "an-agent", is_agent=True), "images style resolve",
                                        {"sectionId": section, "use": use, "imageType": image_type}, staff=staff)
    context.envelope = {"ok": True, "result": result}


@when('an agent puts a picture on the Story with "images apply {rest}"')
def run_apply(context, rest):
    context.applied = []

    def image_apply(self, principal, **arguments):
        context.applied.append(arguments)
        context.receipts_seen = getattr(self, "guidance_receipts", ())
        return {"ok": True, "op": "image_apply", "result": {"versionId": "v-4"}}

    _patch(context, command_runner.StaffReads, "image_apply", image_apply)
    _cli(context, ["images", "apply", *shlex.split(rest)])


@then("the site's apply operation received the same arguments as without the flag")
def same_arguments(context):
    assert context.status == 0 and context.applied == [{"candidateId": "candidate-1", "story": "story-1", "use": "cover", "alt": "A cabinet",
                                                         "expectedCurrentVersionId": "v-3"}], (context.applied, context.err)


@then('the receipt "{receipt}" is kept for the write\'s checks')
def receipt_kept(context, receipt):
    assert "+".join(str(part) for part in context.receipts_seen) == receipt, context.receipts_seen


@then('the picture write is refused with "{code}" and the usage line of "{words}"')
def refused(context, code, words):
    assert context.status != 0 and "not a guidance receipt" in context.err and usage_line(BY_PATH[tuple(words.split())], True) in context.err, context.err


@then("the site's apply operation was not called")
def not_called(context):
    assert context.applied == []


@when('the agent sends "{command}" to the papyrus tool for a receipt')
def send(context, command):
    staff = command_runner.StaffReads(context.client)
    staff.available_commands = hosted_commands({}, tenant=None, single_publication=True)
    context.envelope = call_tool(command_runner.Principal("staff", "an-agent", is_agent=True), "papyrus", {"command": command}, staff=staff)


@then('"{path}" in the working folder holds the receipt "{receipt}"')
def sidecar_receipt(context, path, receipt):
    from features_backend.steps.figures_steps import _work

    record = json.loads((_work(context) / path).read_text(encoding="utf-8"))
    assert record["guidance"] == receipt, record
