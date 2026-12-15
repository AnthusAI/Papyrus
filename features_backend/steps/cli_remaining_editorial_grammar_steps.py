"""Steps for features_backend/cli/cli-remaining-editorial-grammar.feature. The typing, exit code, error, output and stage steps are those of cli-grammar-front-end.feature and
cli-visuals-system-grammar.feature; this file adds recording a wrapped function and the hosted rating commands. No network, login or AWS."""
from __future__ import annotations

from features_backend.fixtures.tool_session import call_tool as configured_tool
import importlib
import json

from behave import given, then, when

from papyrus_content import command_runner, rating_handlers
from papyrus_content.images.handlers import Outcome



@given('the function "{target}" records the words it receives')
def record_function(context, target):
    from unittest.mock import patch

    module_name, _, name = target.partition(":")
    module = importlib.import_module(f"papyrus_content.{module_name}")
    context.received = []
    started = patch.object(module, name, lambda argv, **options: context.received.append(list(argv)))
    started.start()
    context.add_cleanup(started.stop)


@then('the CLI succeeds and the function received "{words}"')
def received(context, words):
    import shlex

    assert context.grammar_cli.status == 0, context.grammar_cli.err
    assert context.received == [shlex.split(words)], context.received


@then("the CLI succeeds and the function received nothing")
def received_nothing(context):
    assert context.grammar_cli.status == 0, context.grammar_cli.err
    assert context.received == [], context.received


@then('the CLI output lists the group "{group}" under the job "{job}"')
def group_under_job(context, group, job):
    section = context.grammar_cli.out.split(f"\n{job}\n", 1)[1].split("\n\n", 1)[0]
    assert any(line.split()[:1] == [group] for line in section.splitlines()), context.grammar_cli.out


@then('the CLI output lists none of the groups "{groups}"')
def no_groups(context, groups):
    listed = {line.split()[0] for line in context.grammar_cli.out.split("Not yet in the new grammar", 1)[0].splitlines() if line.startswith("  ") and line.strip()}
    gone = {name.strip() for name in groups.split(",")}
    assert not listed & gone, listed & gone
    assert not any(line.startswith(f"  {name} ") for name in gone for line in context.grammar_cli.out.splitlines()), context.grammar_cli.out


@given("a site on the papyrus tools whose rating handlers record what they are asked")
def rating_site(context):
    from unittest.mock import patch

    context.asked = []

    def recorder(name):
        def handle(client, arguments, caller):
            context.asked.append((name, dict(arguments), caller.kind))
            return Outcome({"lineageId": arguments["story"], "stars": arguments.get("stars") or 4, "suggested": 4, "changed": False, "candidate": False,
                            "suggestedBy": "agent:x", "run": None, "ratedBy": "an editor"}, "site")
        return handle

    handlers = {name: recorder(name) for name in ("ratings_suggest", "ratings_confirm")}
    started = patch.dict(rating_handlers.RATING_HANDLERS, handlers)
    started.start()
    context.add_cleanup(started.stop)


def _staff(context):
    staff = command_runner.StaffReads(object())
    staff.site_names = frozenset({"x"})
    return staff


@when('the agent runs the rating command "{command}" on {tool}')
def agent_runs(context, command, tool):
    try:
        context.answer = configured_tool(command_runner.Principal("staff", "x", is_agent=True), tool, {"command": command}, staff=_staff(context))
    except command_runner.ToolError as error:   # the hosted function turns a refusal into the error envelope with this code
        context.answer = {"ok": False, "error": {"code": error.code, "message": str(error)}}


def suggestion_asked(context, story, stars):
    assert context.answer["ok"] is True, context.answer
    assert context.asked == [("ratings_suggest", {"story": story, "stars": stars}, "agent")], context.asked


@then('the answer is ok and the suggestion handler was asked for "{story}" with {stars:d} stars as an agent')
def answer_ok_and_asked(context, story, stars):
    suggestion_asked(context, story, stars)


@then('the rating command is refused with "{code}"')
def refused(context, code):
    assert context.answer["ok"] is False and context.answer["error"]["code"] == code, context.answer


@then("the answer is ok")
def answer_is_ok(context):
    assert context.answer["ok"] is True, context.answer


@then("a rating handler was asked to confirm")
def confirmed(context):
    assert [item for item in context.asked if item[0] == "ratings_confirm"], context.asked


@when('the person confirms the rating of "{story}" on the command line')
def person_confirms(context, story):
    from unittest.mock import patch

    from papyrus_content import actor_identity

    patched = patch.object(actor_identity, "actor_kind", lambda *a, **k: "person")   # a person at a terminal; the agent-runtime markers of this process do not count
    patched.start()
    context.add_cleanup(patched.stop)
    context.execute_steps(f'When the person types "papyrus stories rating confirm {story} --json"')


@then('the CLI succeeds and the confirm handler was asked for "{story}" as a person')
def confirm_asked(context, story):
    assert context.grammar_cli.status == 0, context.grammar_cli.err
    assert [item for item in context.asked if item[0] == "ratings_confirm"] == [("ratings_confirm", {"story": story}, "person")], context.asked
    assert json.loads(context.grammar_cli.out)["ok"] is True
