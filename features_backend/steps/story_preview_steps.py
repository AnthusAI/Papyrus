"""Steps for features_backend/mcp/story-preview.feature. The connection is that of mcp-unified-tools.feature (the hosted tools function's own handler); the site behind it is
features_backend/fixtures/story_preview_site.py: the standard fixture site projected into a fake CMS, answering the Story's versions and ``storyCommand`` through the
operation table and the projector the content-actions function runs."""
import io
import json
import os
import re
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from behave import given, then, when

from features_backend.fixtures.story_preview_site import (
    FOREIGN_LINEAGE,
    LINEAGE,
    SECOND_DRAFT_TEXT,
    StoryPreviewSite,
)
from features_backend.fixtures.tool_session import AGENT_ENV, connection_arguments
from papyrus_content import grammar_cli
from papyrus_content.command_runner import StaffReads

EDITOR = {"kind": "staff", "subject": "editor", "idToken": "token"}
READER = {"kind": "reader", "siteSubject": "ss1_" + "a" * 43}
CONSOLE = "https://cms.example/newsroom"


class SiteClient:
    tenant_id = None

    def __init__(self, site):
        self.graphql = site.graphql


def ask(context, command, principal=EDITOR):
    command = command.replace("<id>", LINEAGE)
    context.result = context.handler.handler({"operation": "call", "principal": principal, "name": "papyrus", "arguments": connection_arguments({"command": command})}, None)
    context.answer = context.result["structuredContent"]


def unique(text):
    return next(line for line in text.splitlines() if line.strip() and not line.startswith("Fords predate"))


@given("a Story with a saved draft version 3 that is not published")
def a_story_with_drafts(context):
    context.preview_site = StoryPreviewSite()
    context.add_cleanup(context.preview_site.cleanup)
    graphql = patch.object(context.handler.UserPoolClient, "graphql", lambda self, query, variables=None: context.preview_site.graphql(query, variables))
    graphql.start()
    context.add_cleanup(graphql.stop)
    context.preview_text = {2: unique(context.preview_site.versions[2]["bodyMarkus"]), 3: unique(SECOND_DRAFT_TEXT)}


@given("a signed-in reader")
def a_signed_in_reader(context):
    context.principal = READER


@given("a Story that belongs to a different site")
def a_story_of_another_site(context):
    context.lineage = FOREIGN_LINEAGE


@given("the preview of a Story is open in the panel")
def the_preview_is_open(context):
    ask(context, "stories preview show <id>")
    assert context.answer["ok"] is True and context.answer["result"]["preview"]["versionNumber"] == 3, context.answer
    context.shown = context.answer["result"]["preview"]


@given("a host that does not render MCP Apps")
def a_host_without_apps(context):
    environment = patch.dict(os.environ, {"PAPYRUS_CONSOLE_URL": CONSOLE})
    environment.start()
    context.add_cleanup(environment.stop)


@when('a staff member\'s agent runs the command "{command}"')
@when('the agent runs the command "{command}"')
def the_agent_runs(context, command):
    ask(context, command)


@when('the command "{command}" is called')
def the_command_is_called(context, command):
    ask(context, command, getattr(context, "principal", EDITOR))


@when('a staff member of this site runs "{words}" with its id')
def runs_with_its_id(context, words):
    ask(context, f"{words} {context.lineage}")


@when('the agent saves a revision and runs the command "{command}" again')
def saves_and_runs_again(context, command):
    context.new_text = "Fords predate bridges.\n\nA fourth version, saved while the panel was open.\n"
    context.new_number = context.preview_site.save_revision(context.new_text)
    ask(context, command)


@when('the command "papyrus {line}" runs on the command line')
def runs_on_the_command_line(context, line):
    context.line = line.replace("<id>", LINEAGE)
    site_client = SiteClient(context.preview_site)
    staff = StaffReads(site_client)
    for name, replacement in (("_staff", lambda client, verb: staff), ("_site_for", lambda verb, site: None)):
        patched = patch.object(grammar_cli, name, replacement)
        patched.start()
        context.add_cleanup(patched.stop)
    environment = patch.dict(os.environ, AGENT_ENV)
    environment.start()
    context.add_cleanup(environment.stop)
    context.printed = {}
    for flags in (("", " --full") if line.startswith("stories preview show") else ("",)):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = grammar_cli.run([*context.line.split(), *flags.split()], client=object(), out=out, err=err)
        assert status == 0, err.getvalue() or out.getvalue()
        context.printed[flags.strip()] = out.getvalue()
    ask(context, line)


def preview(context):
    assert context.result.get("isError") is not True and context.answer["ok"] is True, context.answer
    return context.answer["result"]["preview"]


@then("the result holds the article markup of version {number:d}")
def holds_the_markup_of_version(context, number):
    found = preview(context)
    assert found["versionNumber"] == number and context.preview_text[number] in found["markup"], found["markup"][:400]
    context.markup = found["markup"]


@then("the markup equals what the projector draws for that version")
def equals_the_projector(context):
    drawn = context.preview_site.drawn_by_the_projector(3)
    assert context.markup == drawn["article"]["markup"], "the article is not what the page build draws"
    assert context.markup.split("<article", 1)[1] in drawn["page"], "the article is not what the public page holds"


@then('the result names the site\'s stylesheets and the view "{view}"')
def names_stylesheets_and_view(context, view):
    found = preview(context)
    assert found["stylesheets"] and all(address.startswith(context.preview_site.origin + "/") for address in found["stylesheets"]), found["stylesheets"]
    assert context.result["_meta"]["papyrus"]["view"] == view, context.result.get("_meta")
    assert "stories preview show" in context.result["_meta"]["papyrus"]["availableCommands"]


@then("the markup has no page actions")
def no_page_actions(context):
    found = preview(context)["markup"]
    assert "data-papyrus-page-actions" not in found and "markus-copy-md" not in found and "View as Markdown" not in found
    assert "data-papyrus-page-actions" in context.preview_site.drawn_by_the_projector(3)["page"], "the public page keeps its page actions"


@then("nothing was written to the site's store")
def nothing_was_written(context):
    assert context.preview_site.store.writes == [], context.preview_site.store.writes


@then("the markup is version 2's")
def the_markup_is_version_two(context):
    found = preview(context)
    assert found["versionNumber"] == 2 and context.preview_text[2] in found["markup"] and context.preview_text[3] not in found["markup"]


@then("it is refused as forbidden and no markup is returned")
def refused_as_forbidden(context):
    assert context.result["isError"] and context.answer["ok"] is False and context.answer["error"]["code"] == "forbidden", context.answer
    assert "markup" not in json.dumps(context.answer) and context.preview_site.requests == []


@then("the call is answered not_found")
def answer_is_not_found(context):
    assert context.result["isError"] and context.answer["ok"] is False and context.answer["error"]["code"] == "not_found", context.answer
    assert "markup" not in json.dumps(context.answer)


@then("nothing was drawn")
def nothing_was_drawn(context):
    assert not [query for query, _variables in context.preview_site.requests if "storyCommand(" in query], "the site was asked to draw another site's Story"


@then("the result holds the new version number and the new text")
def holds_the_new_version(context):
    found = preview(context)
    assert found["versionNumber"] == context.new_number != context.shown["versionNumber"], found["versionNumber"]
    assert unique(context.new_text) in found["markup"] and unique(context.new_text) not in context.shown["markup"]


@then("the text result gives the title, the version and the Story's console address")
def text_gives_title_version_and_console(context):
    found = json.loads(context.result["content"][0]["text"])["result"]["preview"]
    assert found["title"] == "Fords and Crossings" and found["versionNumber"] == 3, found
    from papyrus_content.console_links import story_newsroom_path

    assert found["consoleUrl"] == f"{CONSOLE}{story_newsroom_path(context.preview_site.versions[3])}", found.get("consoleUrl")


@then("it prints the title and version")
def prints_title_and_version(context):
    text = context.printed[""]
    assert "Fords and Crossings" in text and "version 3" in text and "drawn in the Papyrus app" in text, text
    assert "<article" not in text and "<nav" not in text, "the markup is printed only with --full"


@then('with "--full" it prints the same markup the MCP result holds')
def full_prints_the_markup(context):
    assert preview(context)["markup"] in context.printed["--full"]


@then('the preview link has the state "{state}" and the address "{address}"')
def the_link_has_state(context, state, address):
    assert context.result.get("isError") is not True and context.answer["ok"] is True, context.answer
    link = context.answer["result"]["previewLink"]
    assert link["state"] == state and link["url"] == address, link


@then("the preview link note distinguishes the live address from an exact editorial review")
def the_link_note_says(context):
    assert "--version N" in context.answer["result"]["previewLink"]["note"], context.answer


@then("the pending link is pinned to draft version {number:d} on the publication")
def pending_link_is_pinned(context, number):
    assert context.answer["ok"] is True, context.answer
    link = context.answer["result"]["previewLink"]
    assert link["state"] == "pending-review" and link["versionNumber"] == number, link
    assert re.fullmatch(rf"https://news\.example/api/story-preview/[a-f0-9]{{8}}/{number}\?revision=[a-f0-9]{{64}}", link["url"]), link
    assert "editor" in link["note"] and "markup" not in link


@then("it prints the same editorial link as MCP")
def same_editorial_link(context):
    assert context.answer["ok"] is True, context.answer
    assert context.answer["result"]["previewLink"]["url"] in context.printed[""]


@then("the preview link is refused and no address is returned")
def no_link_in_refusal(context):
    assert context.answer["ok"] is False and "previewLink" not in context.answer.get("result", {}), context.answer
    assert "/essays/fords/" not in str(context.answer)
