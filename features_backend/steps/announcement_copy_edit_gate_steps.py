"""The copy edit gate before the channel (features_backend/announcements/announcement-copy-edit-gate.feature). No network, no AWS, no real account."""
from __future__ import annotations

import sys
from contextlib import ExitStack
from pathlib import Path

from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.announcements.copy_edit_gate import CHECK_COULD_NOT_RUN, CopyEdit  # noqa: E402
from papyrus_content.announcements.link_guard import VerifiedShare  # noqa: E402
from papyrus_content.announcements.post import tagged_link  # noqa: E402
from papyrus_content.announcements.x_runner import HandoffBlocked, _GuardedTransport  # noqa: E402

CANONICAL = "https://example.test/articles/abcd1234/a-story/"
LINK_POST = "A plain post about a study.\n\n" + tagged_link(CANONICAL)


class ChannelThatRemembers:
    def __init__(self):
        self.received = []

    def submit(self, row, text, event_id):
        self.received.append(text)


class StoreWithRules:
    def list_policies(self):
        return [{"scope": "announcements", "enabled": True}]


def violation(message):
    return {"findings": [{"status": "violation", "message": message, "excerpt": ""}]}


def copy_edit_that_flags(context, flagged_words):
    def check(arguments, services, prepared=None):
        return violation("Do not close on a saying.") if flagged_words in arguments["body"] else {"findings": []}

    edit = CopyEdit(store=StoreWithRules(), services=object(), check=check)
    edit._pack_and_context = lambda section, language: ({}, {"language": "en"}, {})
    return lambda row, posts: edit.problems_or_held(posts)


def prepare(context, copy_edit, text, row=None):
    context.channel = ChannelThatRemembers()
    context.words = text
    context.row = row or {"id": "delivery-1"}
    context.copy_edit = copy_edit
    context.blocked = None


@given("an announcement whose words break one of the site's writing rules")
def _(context):
    prepare(context, copy_edit_that_flags(context, "plain post"), LINK_POST)


@given("an announcement whose words break no rule")
def _(context):
    prepare(context, copy_edit_that_flags(context, "never present"), LINK_POST)


@given("a thread whose second post breaks one of the site's writing rules")
def _(context):
    from papyrus_content.announcements import thread

    posts = [thread.Post("lead", "First post of the thread.", None), thread.Post("summary", "Second post, a plain saying.", None), thread.Post(thread.LINK_POST, "Last. " + tagged_link(CANONICAL), None)]
    prepare(context, copy_edit_that_flags(context, "plain saying"), "\n\n".join(post.text for post in posts), {"id": "delivery-1"})
    context.stack = ExitStack()
    context.stack.enter_context(patch.object(thread, "is_thread", lambda row: True))
    context.stack.enter_context(patch.object(thread, "posts_of", lambda row, text: posts))
    context.add_cleanup(context.stack.close)


@given("an announcement and a copy edit that cannot run")
def _(context):
    edit = CopyEdit(store=StoreWithRules(), services=object(), check=lambda *a, **k: {}, sleep=lambda seconds: None)

    def cannot_run(section, language):
        raise RuntimeError("editorial checks are off")

    edit._pack_and_context = cannot_run
    prepare(context, lambda row, posts: edit.problems_or_held(posts), LINK_POST)


@when("the send step hands the announcement to the channel")
def _(context):
    share = VerifiedShare(canonical_url=CANONICAL, image={"url": "https://example.test/cover.png"})
    transport = _GuardedTransport(context.channel, guard=lambda row, text: share, require_image=lambda: False, before_submit=lambda row: None, copy_edit=context.copy_edit)
    try:
        transport.submit(context.row, context.words, "event-1")
    except HandoffBlocked as blocked:
        context.blocked = str(blocked)


@given("an announcement whose copy edit starts an event loop of its own")
def _(context):
    import asyncio

    async def the_lane_the_way_the_classifier_runs_it():
        return {"findings": []}

    edit = CopyEdit(store=StoreWithRules(), services=object(), check=lambda *a, **k: asyncio.run(the_lane_the_way_the_classifier_runs_it()), sleep=lambda seconds: None)
    edit._pack_and_context = lambda section, language: ({}, {"language": "en"}, {})
    prepare(context, lambda row, posts: edit.problems_or_held(posts), LINK_POST)


@when("the send step hands the announcement to the channel inside a running event loop")
def _(context):
    import asyncio

    async def inside_the_procedure_runner():
        share = VerifiedShare(canonical_url=CANONICAL, image={"url": "https://example.test/cover.png"})
        transport = _GuardedTransport(context.channel, guard=lambda row, text: share, require_image=lambda: False, before_submit=lambda row: None, copy_edit=context.copy_edit)
        try:
            transport.submit(context.row, context.words, "event-1")
        except HandoffBlocked as blocked:
            context.blocked = str(blocked)

    asyncio.run(inside_the_procedure_runner())


@then("the channel received nothing")
def _(context):
    assert context.channel.received == []


@then("the hold says the copy edit found problems and names the rule")
def _(context):
    assert "copy edit found problems" in context.blocked and "Do not close on a saying." in context.blocked


@then("the hold names the second post")
def _(context):
    assert context.blocked and ("Post 2" in context.blocked or "thread" in context.blocked.lower())


@then("the hold says the words were not checked")
def _(context):
    assert CHECK_COULD_NOT_RUN in context.blocked


@then("the channel received exactly that text")
def _(context):
    assert context.channel.received == [context.words] and context.blocked is None


@given("the site's announcement rules and words that break one of them")
def _(context):
    from papyrus_content import editorial_checks

    def check(arguments, services, prepared=None):
        return violation("Do not close on a saying.") if "never present" in arguments["body"] else {"findings": []}

    context.channel = ChannelThatRemembers()
    context.words = "A plain post that is never present."
    context.stack = ExitStack()
    context.stack.enter_context(patch.object(editorial_checks, "check_editorial", check))
    context.stack.enter_context(patch.object(CopyEdit, "_pack_and_context", lambda self, section, language: ({}, {"language": "en"}, {})))
    context.add_cleanup(context.stack.close)
    context.services = editorial_checks.Services(store=StoreWithRules())


@when("someone asks the site to check those words")
def _(context):
    from papyrus_content.editorial_checks import handle

    context.answer = handle("checkAnnouncementWords", {"body": context.words}, context.services)


@then("the answer lists the rule that was broken and says the words are not clean")
def _(context):
    assert context.answer["clean"] is False and context.answer["problems"] == ["Do not close on a saying."]


@given("a thread whose link post is only the Story's title and the rules would flag that title")
def _(context):
    from papyrus_content.announcements import thread

    posts = [thread.Post("lead", "First post of the thread.", None), thread.Post(thread.LINK_POST, "A Title With No Actor " + tagged_link(CANONICAL), None)]
    prepare(context, copy_edit_that_flags(context, "A Title With No Actor"), "\n\n".join(post.text for post in posts), {"id": "delivery-1"})
    context.stack = ExitStack()
    context.stack.enter_context(patch.object(thread, "is_thread", lambda row: True))
    context.stack.enter_context(patch.object(thread, "posts_of", lambda row, text: posts))
    context.add_cleanup(context.stack.close)


@then("the copy edit does not hold it")
def _(context):
    assert "copy edit found problems" not in (context.blocked or "")
