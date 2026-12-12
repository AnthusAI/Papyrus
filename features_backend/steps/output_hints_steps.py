"""Steps for features_backend/guidance/output-hints.feature: hints on the command line and on the papyrus tool, with the site replaced by fakes."""
from __future__ import annotations

import importlib
import io
import json
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.design_system_index import DesignSystemIndex
from features_backend.fixtures.tool_session import call_tool
from papyrus_content import command_runner, grammar_cli, hints
from papyrus_content.figures.figures_test import METADATA, SOURCE
from papyrus_content.guidelines import figure_rules
from papyrus_content.hints.conditions import FIGURE_CRITERIA as CRITERIA   # what the figures skill asks for; FIGURE holds all four
from papyrus_content.hosted_commands import hosted_commands

hint_selection = importlib.import_module("papyrus_content.hints.select")   # the module, not the function the package exports under the same name
FIGURE = {**METADATA, "slug": "flow"}


def _packaged_rules(client, packaged, guidelines=None):
    return {"text": packaged, "source": "packaged", "reference": None}


def _patch(context, target, name, value):
    started = patch.object(target, name, value)
    started.start()
    context.add_cleanup(started.stop)


def _site(context):
    if not getattr(context, "hint_site", False):
        _patch(context, figure_rules, "figure_rules", _packaged_rules)
        context.hint_site = True


def _extra_entry(context, entry, condition_name, condition):
    _site(context)
    _patch(context, hint_selection, "_TABLE", (*hint_selection.load_table(), entry))
    from papyrus_content.hints import conditions

    _patch(context, conditions, "CONDITIONS", {**conditions.CONDITIONS, condition_name: condition})


def _ask(context, command_words, **arguments):
    staff = command_runner.StaffReads(DesignSystemIndex())
    staff.available_commands = hosted_commands({}, tenant=None, single_publication=True)
    context.envelope = call_tool(command_runner.Principal("staff", "an-agent", is_agent=True), "papyrus", {**arguments, "argv": command_words}, staff=staff)


@given("a figure that passes its check")
def figure_that_passes(context):
    _site(context)


@when('an agent runs "figures check" on the figure as {mode} on the command line')
def run_on_command_line(context, mode):
    path = context.scenario_dir = __import__("tempfile").mkdtemp()
    body = f"{path}/figure.svg"
    with open(body, "w", encoding="utf-8") as handle:
        handle.write(SOURCE)
    out, err = io.StringIO(), io.StringIO()
    flags = ["--json"] if mode == "JSON" else []
    context.status = grammar_cli.run(["figures", "check", "--metadata", json.dumps(FIGURE), "--neutral-default", "--body-file", body, *flags], client=DesignSystemIndex(), out=out, err=err)
    context.out = out.getvalue()


@then('the envelope has "ok" true and its usual result')
def usual_result(context):
    context.envelope = json.loads(context.out)
    assert context.status == 0 and context.envelope["ok"] is True and context.envelope["result"]["ok"] is True, context.out
    assert context.envelope["result"]["designSystem"] and context.envelope["result"]["rules"]["source"] == "packaged", context.out


@then('the envelope\'s hints include a hint "{hint_id}" of kind "{kind}" whose command is "{command}"')
def one_hint(context, hint_id, kind, command):
    found = [hint for hint in context.envelope["hints"] if hint["id"] == hint_id]
    assert len(found) == 1 and found[0]["kind"] == kind and found[0]["command"] == command, context.envelope["hints"]


@then("the hint has a why of one sentence")
def one_sentence(context):
    why = [hint for hint in context.envelope["hints"] if hint.get("command")][0]["why"]
    assert why.endswith(".") and why.count(". ") == 0 and len(why) <= 140, why


@then('a line is "hint", "recommended", the command and the why, separated by tabs')
def last_line(context):
    fields = [line for line in context.out.splitlines() if line.startswith("hint\trecommended")][-1].split("\t")
    assert fields[:3] == ["hint", "recommended", "papyrus figures render ./flow"] and fields[3].startswith("The check reads only the text"), fields


@when('an agent sends "skills list" to the papyrus tool')
def skills_list(context):
    _ask(context, ["skills", "list"])


@then("the envelope has no hints key")
def no_hints(context):
    assert context.envelope["ok"] is True and "hints" not in context.envelope, context.envelope


@given("five hints apply to one answer and one of them is required")
def five_hints(context):
    context.table_of_five = tuple(hints.Entry(id=f"h{number}", after="figures check", when="yes", kind="required" if number == 4 else "related", why=f"Reason {number}.",
                                              command="papyrus figures rules show") for number in range(5))


@when("the answer is built")
def build_answer(context):
    context.found = hints.select(hints.Facts("figures check"), table=context.table_of_five, conditions={"yes": lambda facts: True})


@then("it carries three hints and the first is the required one")
def three_required_first(context):
    assert len(context.found) == 3 and context.found[0]["kind"] == "required" and context.found[0]["id"] == "h4", context.found


@given('a hint after "figures check" names a command that writes')
def writing_hint(context):
    entry = hints.Entry(id="test.writes", after="figures check", when="always", kind="related", why="A write.",
                        command="papyrus stories steps complete story-1 --step fact_check --note Checked")
    _extra_entry(context, entry, "always", lambda facts: True)


@when('an agent sends "figures check" with {which} to the papyrus tool')
def send_check(context, which):
    _site(context)
    metadata = {key: value for key, value in FIGURE.items() if key not in CRITERIA} if "leaves them out" in which else FIGURE
    _ask(context, ["figures", "check", "--neutral-default", "--metadata", json.dumps(metadata)], body=SOURCE)


@then('that hint\'s tool is "{tool}"')
def tool_of(context, tool):
    found = [hint for hint in context.envelope["hints"] if hint["id"] == "test.writes"]
    assert found and found[0]["tool"] == tool, context.envelope


@then('no hint carries the command "{command}"')
def no_command(context, command):
    assert all(hint.get("command") != command for hint in context.envelope.get("hints", [])), context.envelope


@then('one hint is for "{who}" and says a person draws the pictures on a machine with Chrome')
def words_for_person(context, who):
    found = [hint for hint in context.envelope["hints"] if hint.get("for") == who]
    assert len(found) == 1 and "command" not in found[0] and "a person runs papyrus figures render" in found[0]["why"] and "Chrome" in found[0]["why"], context.envelope


@given('a hint\'s condition after "figures check" raises an error')
def broken_condition(context):
    _patch(context, hint_selection, "_TABLE", (hints.Entry(id="test.broken", after="figures check", when="broken", kind="required", why="Never.",
                                                           command="papyrus figures rules show"),))
    from papyrus_content.hints import conditions

    _site(context)
    _patch(context, conditions, "CONDITIONS", {"broken": lambda facts: 1 / 0})


@then("the result is the figure check's own and the envelope has no hints key")
def unchanged(context):
    result = context.envelope["result"]
    assert context.envelope["ok"] is True and result["ok"] is True and result["problems"] == [] and "hints" not in context.envelope, context.envelope
