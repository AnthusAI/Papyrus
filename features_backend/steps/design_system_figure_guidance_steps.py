"""Figure guidance with --with-design-system (features_backend/guidelines/design-system-with-figure-guidance.feature). The in-memory site of design_system_steps.py;
no network, no AWS."""
from __future__ import annotations

import io
import json
import shlex
from unittest.mock import patch

from behave import then, when

from papyrus_content.figures import records

FONT_MARK = "not really a font"


@when('an agent runs "{line}" on the command line')
def runs_on_command_line(context, line):
    """The words through the papyrus grammar, against the in-memory site: the same verb and handler the hosted papyrus tool serves."""
    from papyrus_content import grammar_cli

    out, err = io.StringIO(), io.StringIO()
    with patch.object(records, "open_records", lambda *_: context.ds_store):
        context.status = grammar_cli.run(shlex.split(line), client=context.ds_backend, out=out, err=err)
    context.guide_output, context.guide_error = out.getvalue(), err.getvalue()
    assert context.status == 0, (context.status, context.guide_error, context.guide_output)


@when('an agent connected over MCP sends "{line}" to the papyrus tool')
def sends_over_mcp(context, line):
    from papyrus_content.command_runner import Principal, StaffReads
    from papyrus_content.mcp_tools import call_tool

    staff = StaffReads(context.ds_backend)
    provenance = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Anthropic", "agentProduct": "Claude", "modelName": "test", "modelVersionStatus": "unavailable"}
    with patch.object(records, "open_records", lambda *_: context.ds_store):
        context.answer = call_tool(Principal("staff", "agent-1", is_agent=True), "papyrus", {"command": line, "provenance": provenance}, staff=staff)


@then("the printed text lists the figure roles in light and in dark")
def roles_in_both_themes(context):
    lines = context.guide_output.splitlines()
    light = next(line for line in lines if line.startswith("roles (light): "))
    dark = next(line for line in lines if line.startswith("roles (dark): "))
    for role in ("page", "ground", "ink", "focal", "on-focal", "brand"):
        assert f"{role} #" in light and f"{role} #" in dark, (light, dark)
    assert "page #f7f7f7" in light and "page #0d0f12" in dark, (light, dark)


@then("the JSON answer names the font files with their sizes and holds none of their bytes")
def fonts_named(context):
    bundle = json.loads(context.guide_output)["result"]["figureDesignSystem"]
    files = {font["file"]: font["byteSize"] for font in bundle["fonts"]}
    assert set(files) == {"fonts/Display.ttf", "fonts/Text.ttf"} and all(isinstance(size, int) and size > 0 for size in files.values()), bundle["fonts"]
    assert FONT_MARK not in json.dumps(bundle)


@then("the JSON answer names the component preview and the example's figure.svg without their text")
def previews_named(context):
    bundle = json.loads(context.guide_output)["result"]["figureDesignSystem"]
    assert "components/Node/preview.html" in bundle["otherFiles"], bundle["otherFiles"]
    assert bundle["examples"] == [{"name": "examples/one", "svg": "examples/one/figure.svg", "metadata": {"slug": "one", "kind": "diagram"}}], bundle["examples"]
    dumped = json.dumps(bundle)
    assert "@dsCard" not in dumped and "<rect" not in dumped and "<svg" not in dumped


@then('the tool\'s answer carries design system version {version:d} with the dark colour of the "{role}" role')
def mcp_answer_carries(context, version, role):
    assert context.answer["ok"] is True, context.answer
    bundle = context.answer["result"]["figureDesignSystem"]
    assert bundle["stored"] is True and bundle["version"] == version, bundle
    assert bundle["roles"]["dark"][role].startswith("#") and bundle["roles"]["dark"][role] != bundle["roles"]["light"][role], bundle["roles"]
