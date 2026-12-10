"""An agent drafts and schedules an X thread for a person through the papyrus command line (features_backend/announcements/announcement-agent-thread-cli.feature).

The words are run through the real grammar front end (``papyrus announcements ...``) over the specs' world. The announcements write door gives the call the signed-in person's name from the
verified identity; here the same name is put on the caller, so the records see what the door would give them."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from unittest import mock

import yaml
from behave import given, then, when

for entry in (Path(__file__).resolve().parent,):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import grammar_cli  # noqa: E402
from papyrus_content.announcements import thread  # noqa: E402
from papyrus_content.announcements.eligibility import load_story  # noqa: E402
from papyrus_content.images.handlers import Caller  # noqa: E402

from announcements_steps import x_row_fresh, x_rows  # noqa: E402,F401
from x_article_thread_steps import handlers as thread_handlers  # noqa: E402

PERSON = "ellie"


def run(context, line, *, agent=True, stdin=None):
    """Type ``line`` (without the leading ``papyrus``) at the command line; keep the status and the parsed answer."""
    table = thread_handlers(context)

    def identified(function):
        return lambda arguments, caller: function(arguments, Caller(kind=caller.kind, subject=PERSON, request_id=caller.request_id))

    from papyrus_content.announcements import list_handlers

    handlers = {**list_handlers.with_client(context.backend, delivery_files=context.files), **{name: identified(function) for name, function in table.items()}}
    out, err = io.StringIO(), io.StringIO()
    declared = ({"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Anthropic", "agentProduct": "Claude", "modelName": "Claude", "modelVersionStatus": "unavailable"}
                if agent else {"actorKind": "person"})
    environment = {"PAPYRUS_SITE": "", "PAPYRUS_GRAPHQL_AUTH": "", "PAPYRUS_PROVENANCE": json.dumps(declared)}
    words = line.replace("SAME", getattr(context, "lineage", "")).split()
    with mock.patch("papyrus_content.mcp_automation_commands.StaffAutomationCommands._operation_handlers", lambda self: handlers), \
            mock.patch.dict("os.environ", environment, clear=False), mock.patch("sys.stdin", io.StringIO(stdin or "")):
        status = grammar_cli.run(["--json", *words], client=context.backend, out=out, err=err)
    text = out.getvalue() or err.getvalue()
    context.agent_cli = {"status": status, "text": text, "answer": _parsed(text)}
    return context.agent_cli


def _parsed(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


def result(context):
    shown = context.agent_cli
    assert shown["status"] == 0 and shown["answer"] is not None, shown
    return shown["answer"].get("result", shown["answer"])


@given("a published {stars:d}-star Article \"{lineage}\" with three illustrations that nobody announced")
def _published_unannounced(context, stars, lineage):
    from x_article_thread_steps import BODY, _illustrate

    context.lineage = lineage
    context.backend.add_story(lineage, stars=stars, published=True, body=BODY, summary="A secret.")
    _illustrate(context, BODY)


@given("an unpublished {stars:d}-star Article \"{lineage}\" with three illustrations")
def _unpublished(context, stars, lineage):
    from x_article_thread_steps import BODY, _illustrate

    context.lineage = lineage
    context.backend.add_story(lineage, stars=stars, published=False, body=BODY, summary="A secret.")
    _illustrate(context, BODY)
    context.unpublished = lineage


@when('an AI agent types "papyrus {line}" for the person')
def _agent_types(context, line):
    run(context, line)


@when('an AI agent types "papyrus {line}" for the person with the thread as standard input')
def _agent_types_with_thread(context, line):
    run(context, line, stdin=context.edited_thread)


@then("the answer prints the new Delivery's id")
def _prints_id(context):
    shown = context.agent_cli
    delivery = result(context)["id"]
    assert delivery and delivery in shown["text"], shown
    context.thread_delivery = delivery


@then("the Story's X line lists that Delivery")
def _lists_it(context):
    run(context, f"announcements stories list {context.lineage}")
    assert context.thread_delivery in context.agent_cli["text"], context.agent_cli


@when("the agent reads the thread and writes its lead")
def _reads_and_rewords(context):
    run(context, f"announcements threads show {context.thread_delivery}")
    document = dict(result(context))
    posts = [dict(post) for post in document["posts"]]
    assert posts, document
    posts.insert(0, {"text": "A box can keep a secret.", "kind": "lead", "picture": None})   # a started thread has only the link post: the agent writes the lead before it
    context.read_version = int(document.get("version") or document.get("headVersion") or 1)
    context.edited_thread = json.dumps({"posts": posts})


@when("the agent saves it, previews it and schedules it for \"{at}\"")
def _saves_previews_schedules(context, at):
    run(context, f"announcements threads save-revision {context.thread_delivery} --replaces {context.read_version} --body-file -", stdin=context.edited_thread)
    context.saved = dict(context.agent_cli)
    run(context, f"announcements deliveries preview {context.thread_delivery}")
    context.previewed = dict(context.agent_cli)
    run(context, f"announcements schedule {context.thread_delivery} --at {at} --agent Claude")
    context.scheduled_cli = dict(context.agent_cli)


@then("each step succeeded")
def _each_succeeded(context):
    for name in ("saved", "previewed", "scheduled_cli"):
        shown = getattr(context, name)
        assert shown["status"] == 0, (name, shown)


@then("the thread is the Story's one X Delivery and was started and scheduled by the person's agent")
def _recorded(context):
    row = context.deliveries.get(context.thread_delivery)
    history = str(row["history"])
    assert history.count(f"{PERSON} via cli (Claude)") >= 2, history
    assert [r["id"] for r in x_rows(context) if r["state"] != "superseded"] == [context.thread_delivery], x_rows(context)


@then("the agent's command is refused saying \"{words}\"")
def _refused(context, words):
    shown = context.agent_cli
    assert shown["status"] != 0 and words in shown["text"], shown
