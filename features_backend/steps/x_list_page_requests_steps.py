"""A page of the Announcements list is read in a bounded number of requests, whatever its size (announcement-list-lines.feature)."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

for entry in (Path(__file__).resolve().parents[2] / "src", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements.deliveries import Plan  # noqa: E402
from papyrus_content.announcements.link_reads import StoryRef  # noqa: E402

from announcement_records_steps import DEFAULT_POLICY, decide  # noqa: E402


@given("{count:d} Stories were each announced with one X Delivery, a minute apart")
def _many(context, count):
    for number in range(count):
        lineage = f"story-{number:03d}"
        context.stories[lineage] = StoryRef(lineage, f"{lineage}-v1", 1)
        context.backend.items[f"{lineage}-v1"] = {"id": f"{lineage}-v1", "lineageId": lineage, "versionNumber": 1, "title": f"Story {number}"}
        plan = Plan(channel="x", account_id="handle-1", approval="soft", approval_policy=DEFAULT_POLICY, text=f"Words for Story {number}", state="ready")
        decide(context, f"story-published:{lineage}", "story_published", lineage, [plan], f"2026-11-17T{8 + number // 60:02d}:{number % 60:02d}:00Z")
    context.backend.reads.clear()
    context.backend.gets.clear()
    context.backend.batches.clear()


@when("the first page of the Announcements list is read through the door with {size:d} to a page")
def _first_page(context, size):
    from announcement_list_steps import ask

    context.backend.reads.clear()
    context.backend.gets.clear()
    context.backend.batches.clear()
    ask(context, "announcements_recent", {"limit": size})


@then("the page was read in at most {count:d} requests")
def _bounded(context, count):
    backend = context.backend
    single = len(backend.reads) + len(backend.gets)
    assert single + len(backend.batches) <= count, {"index reads": backend.reads, "gets": backend.gets, "batches": backend.batches}


@then("no Announcement on the page was read on its own")
def _none_alone(context):
    shown = {entry["id"] for entry in context.result["announcements"]}
    alone = [(index, key) for index, key in context.backend.reads if any(announcement in key for announcement in shown)]
    assert alone == [] and context.backend.gets == [], {"alone": alone, "gets": context.backend.gets}


@then("every Announcement on the page names its Story's title")
def _titled(context):
    for entry in context.result["announcements"]:
        assert [story["title"] for story in entry["stories"]] == [f"Story {int(entry['stories'][0]['lineageId'].split('-')[1])}"], entry["stories"]
