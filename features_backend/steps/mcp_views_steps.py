"""Steps for features_backend/mcp/mcp-views.feature. The connection steps are those of mcp-unified-tools.feature; the Today stub follows mcp-sites-and-today.feature."""
import json
import re
from pathlib import Path

from behave import given, then, when

from features_backend.fixtures.tool_session import connection_arguments
from papyrus_content.command_grammar import Run, parse_command, tokenize
from papyrus_content.command_registry import BY_PATH, STAFF
from papyrus_content.command_runner import StaffReads
from papyrus_content.mcp_tools import VIEW_COMMANDS, VIEW_VERBS, VIEWS_WAITING_FOR_A_VERB

VIEWS = Path(__file__).resolve().parents[2] / "lib" / "mcp" / "views"
REASON = "Check the dates in the budget story"
PRINCIPAL = {"kind": "staff", "subject": "editor", "idToken": "token"}


def overview(waiting):
    return {"state": "ready", "day": "2026-12-07", "timeZone": "UTC", "rows": [], "totals": {"runs": 0}, "waiting": waiting, "attention": [], "due": [], "goingOut": []}


def stub_today(context, waiting):
    context.overview = overview(waiting)
    context.add_cleanup(lambda: delattr(StaffReads, "today"))
    StaffReads.today = lambda self, principal, **arguments: context.overview


def ask(context, command):
    context.result = context.handler.handler({"operation": "call", "principal": PRINCIPAL, "name": "papyrus", "arguments": connection_arguments({"command": command})}, None)
    context.answer = context.result["structuredContent"]


@given("the site answers Today with one review waiting for a person")
def today_with_a_waiting_review(context):
    stub_today(context, [{"kind": "review", "id": "review-1", "mode": "soft_review", "reason": REASON, "subjectWords": "story story-1", "raisedBy": "editor", "revision": "2026-12-07T10:00:00Z"}])


@given("the site lists no open reviews on the Story")
def no_open_reviews(context):
    context.add_cleanup(lambda: delattr(StaffReads, "reviews_list"))
    StaffReads.reviews_list = lambda self, principal, **arguments: {"reviews": [], "nextToken": None}


@given('the site\'s Today lists an open review whose last change was "{moment}"')
def today_built_from_a_review(context, moment):
    from papyrus_content.today_attention import waiting_for_you

    context.waiting = waiting_for_you([{"id": "review-1", "mode": "soft_review", "reason": REASON, "subject": {"type": "story", "id": "story-1"}, "raisedBy": "editor",
                                        "raisedAt": "2026-12-07T09:00:00Z", "updatedAt": moment}], "UTC", "2026-12-07")


@when("the view checks run")
def view_checks_run(context):
    context.views = {}
    for path in sorted(VIEWS.glob("*.ts")):
        source = path.read_text()
        name = re.search(r'^export const viewName = "([a-z]+)";', source, re.MULTILINE)
        commands = re.search(r"^export const commands = (\[[^\]]*\]) as const;", source, re.MULTILINE)
        if name:
            assert commands, f"{path.name} names a view and exports no commands"
            context.views[name.group(1)] = (path.name, json.loads(commands.group(1)))


@then('the result\'s text and structured content are what the command prints for "{command}"')
def answer_is_the_commands(context, command):
    assert not context.result.get("isError"), context.answer
    assert context.answer == {"ok": True, "result": context.overview}, context.answer
    assert json.loads(context.result["content"][0]["text"]) == context.answer


@then('the result names the view "{view}"')
def names_the_view(context, view):
    assert context.result["_meta"]["papyrus"]["view"] == view, context.result.get("_meta")


@then("the text result lists the review that needs a person")
def text_lists_the_review(context):
    assert REASON in context.result["content"][0]["text"] and REASON in json.dumps(context.answer)


@then("no field of the answer depends on a view")
def nothing_depends_on_a_view(context):
    assert set(context.answer) == {"ok", "result"}
    assert "papyrus" not in context.answer["result"] and "_meta" not in context.answer["result"]


@then('Today\'s waiting row for the review carries the revision "{moment}"')
def row_has_the_revision(context, moment):
    assert [row["revision"] for row in context.waiting] == [moment]


@then('the view commands do not include "{words}"')
def commands_without(context, words):
    offered = context.result["_meta"]["papyrus"]["availableCommands"]
    assert words not in offered and "today" in offered, offered


@then('a "{words}" call sent anyway is refused by the server')
def sent_anyway_is_refused(context, words):
    ask(context, f"{words} review-1 --revision 2026-12-07T10:00:00Z --decision approve")
    assert context.result["isError"] and context.answer["ok"] is False, context.answer


@then("each command a view exports parses through the grammar")
def exports_parse(context):
    for view, (file, words_list) in context.views.items():
        assert words_list, view
        for words in words_list:
            verb = BY_PATH[tuple(words.split())]
            assert verb.command.audience == STAFF, (view, words)
            command_line_only = {f"--{flag}" for flag in verb.cli_flags.values()}   # a flag only the command line has (a file path) is not a word a view sends
            lines = [line[len("papyrus "):] for line in verb.examples if line.startswith(f"papyrus {words}") and not command_line_only & set(line.split())]
            assert lines, f"{view}: {words} has no example line"
            assert all(isinstance(parse_command(tokenize(line)), Run) for line in lines), (view, words)


@then("each view named by a verb has a file, and each file is named by a verb or waits for its verb")
def views_and_files(context):
    assert set(context.views) == set(VIEW_VERBS.values()) | set(VIEWS_WAITING_FOR_A_VERB), (sorted(context.views), sorted(set(VIEW_VERBS.values())))
    for view, (file, _words) in context.views.items():
        assert file == f"{view}.ts", (view, file)


@then("the commands the server offers are the commands the views export")
def server_offers_what_views_export(context):
    for view, (file, words_list) in context.views.items():
        assert tuple(words_list) == VIEW_COMMANDS[view], (view, words_list, VIEW_COMMANDS[view])


@then("the queue reads one stories list for each in-progress stage")
def queue_reads_each_stage(context):
    from papyrus_content.newsroom_context_pack import IN_PROGRESS_STAGES

    found = re.search(r"const DRAFT_STAGES = (\[[^\]]*\]);", (VIEWS / "queue.ts").read_text())
    assert found and json.loads(found.group(1).replace("'", '"')) == list(IN_PROGRESS_STAGES), found
