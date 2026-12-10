"""Steps for stories-operator-verbs.feature. The typing, exit code, error, output and wrapped-function steps are those of cli-grammar-front-end.feature and
cli-remaining-editorial-grammar.feature; the schedule site is the one of stories-grammar.feature. No network, login or AWS."""
from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from unittest.mock import patch

from behave import given, then, when

from papyrus_content import grammar_cli, link_suggestions, command_runner
from papyrus_content.command_registry import BY_PATH
from papyrus_content.mcp_story_commands_test import Site, Staff
from features_backend.fixtures.tool_session import call_tool as call_unified_tool
from papyrus_content.command_runner import InvalidArgument, Principal
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

LINEAGE = "item-story"
AGENT = Principal("staff", "agent-1", is_agent=True)


def _posting(client, calls):
    def graphql(query, variables=None):
        if "addStoryAgentNote" in query:
            calls.append(("agent-note", json.loads(variables["input"])))
            return {"addStoryAgentNote": json.dumps({"ok": True, "attachmentId": "attachment-1"})}
        calls.append(("message", variables))
        client.tables.setdefault("Message", {})[variables["id"]] = {"id": variables["id"], "threadId": variables["threadId"], "sequenceNumber": variables["sequenceNumber"]}
        return {"postMessage": {"id": variables["id"], "authorSub": "sub-1", "authorLabel": "editor", "role": "human", "createdAt": "2026-12-08T12:00:00Z",
                                "sequenceNumber": variables["sequenceNumber"]}}
    return graphql


@given("a Story on a site that records notes")
def notes_site(context):
    context.client = FakeAuthoringClient({"Item": [{"id": LINEAGE, "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current", "headline": "A story", "title": "A story", "stage": "reporting"}]})
    context.calls = []
    context.client.graphql = _posting(context.client, context.calls)
    context.refusal = None


def _staff(context):
    staff = command_runner.StaffReads(context.client)
    staff.site_names = frozenset({"x"})
    return staff


@when('an agent adds a note naming itself "{agent}"')
def agent_note(context, agent):
    call_unified_tool(AGENT, "papyrus_write", {"command": f'stories notes create {LINEAGE} --agent {agent} --summary "Sources checked"', "body": "Two sources agree."}, staff=_staff(context))


@when("an agent adds a note without naming itself")
def unnamed_agent_note(context):
    try:
        call_unified_tool(AGENT, "papyrus_write", {"command": f"stories notes create {LINEAGE}", "body": "A note."}, staff=_staff(context))
    except InvalidArgument as error:
        context.refusal = error


@when("a person adds a note on the command line")
def person_note(context):
    out, err = io.StringIO(), io.StringIO()
    status = grammar_cli.run(["stories", "notes", "create", LINEAGE, "--body", "Check the second source.", "--json"], client=context.client, out=out, err=err)
    assert status == 0, err.getvalue()


@then('the site was asked for an agent note from "{agent}"')
def asked_agent_note(context, agent):
    sent = [payload for kind, payload in context.calls if kind == "agent-note"]
    assert len(sent) == 1 and sent[0]["agent"] == agent and sent[0]["lineageId"] == LINEAGE, context.calls


@then("the person's note was posted as a message in the Story's thread")
def posted_message(context):
    assert [kind for kind, _ in context.calls].count("message") == 1, context.calls
    assert len(context.client.tables["Message"]) == 1


@then("the note is refused and asks for the agent's name")
def asks_for_name(context):
    assert isinstance(context.refusal, InvalidArgument) and "give --agent with the agent's name" in str(context.refusal), context.refusal


@then("no note was written")
def nothing_written(context):
    assert context.calls == [] and not context.client.tables.get("Message"), context.calls


# --- suggest-links on both doors ------------------------------------------------------------------------------------------------------------------
RANKING = {"story": {"lineageId": "story-1", "title": "A story"}, "concepts": [], "linkedStories": 0, "linkedReferences": 0,
           "candidates": {"articles": [{"score": 1.5, "title": "Earlier", "type": "article", "date": "2026-12-01", "shared": ["Budget"], "path": "direct",
                                        "command": "papyrus stories related link story-1 --to earlier"}]}}


@given("a Story whose related content is already ranked")
def ranked(context):
    started = patch.object(link_suggestions, "suggest_links", lambda client, story, **options: json.loads(json.dumps(RANKING)))
    started.start()
    context.add_cleanup(started.stop)


@when('the person runs "{words}" and an agent runs the same words on papyrus')
def both_doors(context, words):
    out = io.StringIO()
    with redirect_stdout(out):
        grammar_cli.run([*words.split(), "--json"], client=Site(), out=out, err=io.StringIO())
    context.cli_answer = json.loads(out.getvalue())["result"]
    staff = Staff(Site())
    staff.site_names = frozenset({"x"})
    answer = call_unified_tool(AGENT, "papyrus", {"command": f"papyrus {words}"}, staff=staff)
    context.tool_answer = answer.get("result", answer)


@then("both answers are the same ranking")
def same_ranking(context):
    assert context.cli_answer["candidates"] == context.tool_answer["candidates"] == RANKING["candidates"], (context.cli_answer, context.tool_answer)


# --- the schedule reads ---------------------------------------------------------------------------------------------------------------------------
@then('the site was asked to list with the states "{first}" and "{second}" and to suggest a time')
def asked_schedule(context, first, second):
    operations = [json.loads(variables["input"]) for query, variables in context.site.requests if "scheduleItem(" in query]
    listed = [entry for entry in operations if entry["operation"] == "schedule_list"]
    assert listed and listed[0]["arguments"]["states"] == [first, second], operations
    assert any(entry["operation"] == "schedule_suggest" for entry in operations), operations


@then("both commands are reads")
def both_reads(context):
    assert all(BY_PATH[("stories", *words)].access == "read" for words in (("scheduled", "list"), ("times", "suggest")))
