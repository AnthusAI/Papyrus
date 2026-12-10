"""Steps for features_backend/stories/stories-list-board-parity.feature. The search document is in memory, written by the real stream consumer; nothing leaves the process."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ranked_discovery_support import SearchSite  # noqa: E402

from papyrus_content.search_document.fakes import story_row  # noqa: E402


def row(lineage, version, state, stage, updated):
    """A stored version: the head carries the head stage key (current or draft); a replaced version does not."""
    return story_row(lineage, version=version, stage=stage, head=state != "superseded", versionState=state, title=f"Title {lineage} v{version}", updatedAt=f"{updated}T10:00:00Z")


def _use(context, *rows):
    site = context.search_site = SearchSite()
    site.built()
    for stored in rows:
        site.stream("Item", None, stored)


def _list(context, *flags):
    status, out, err = context.search_site.cli("stories", "search", "title", "--json", *flags)
    assert status == 0, err
    context.result = json.loads(out)["result"]


@given("a newsroom with a draft Story in the idea stage and a published Story")
def _(context):
    _use(context, row("fresh", 1, "draft", "idea", "2026-11-10"), row("old", 1, "current", "published", "2026-11-01"))


@given("a newsroom with a Story whose first version was replaced by a second in the reporting stage")
def _(context):
    _use(context, row("a", 1, "superseded", "reporting", "2026-11-01"), row("a", 2, "draft", "reporting", "2026-11-02"))


@given("a newsroom with a Story that has a published version and a newer draft in the same stage")
def _(context):
    _use(context, row("a", 1, "current", "copywriting", "2026-11-01"), row("a", 2, "draft", "copywriting", "2026-11-02"))
    # The older version was the head until the draft was saved: the stream carries its loss of the head key.
    older = row("a", 1, "current", "copywriting", "2026-11-01")
    context.search_site.stream("Item", {**older, "headStageKey": "copywriting"}, older)


@given("a newsroom with three draft Stories in the idea stage")
def _(context):
    _use(context, *[row(name, 1, "draft", "idea", f"2026-11-0{index + 1}") for index, name in enumerate("abc")])


@when("an agent lists the Stories in the idea stage")
def _(context):
    _list(context, "--stage", "idea")


@when("an agent lists the Stories in the reporting stage")
def _(context):
    _list(context, "--stage", "reporting")


@when("an agent lists the Stories in that stage")
def _(context):
    _list(context, "--stage", "copywriting")


@when("an agent lists the Stories in the idea stage with a limit of two")
def _(context):
    _list(context, "--stage", "idea", "--limit", "2")


@then("the draft Story is listed once")
def _(context):
    assert [story["lineageId"] for story in context.result["stories"]] == ["fresh"], context.result


@then("the total says one of one")
def _(context):
    assert len(context.result["stories"]) == 1 and context.result["total"] == 1 and context.result["nextToken"] is None, context.result


@then("the Story is listed once, as its second version")
def _(context):
    assert [(story["lineageId"], story["title"]) for story in context.result["stories"]] == [("a", "Title a v2")], context.result


@then("its first version is not listed")
def _(context):
    assert all(story["title"] != "Title a v1" for story in context.result["stories"])


@then("the Story is listed once, as the newer draft")
def _(context):
    assert [(story["lineageId"], story["title"], story["id"]) for story in context.result["stories"]] == [("a", "Title a v2", "a-v2")], context.result


@then("two Stories are listed and the total says two of three")
def _(context):
    assert len(context.result["stories"]) == 2 and context.result["total"] == 3 and context.result["nextToken"], context.result
