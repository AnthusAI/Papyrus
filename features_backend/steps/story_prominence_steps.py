"""Story prominence: tiers, dwell windows, slots, the row planner and listings.prominence (features_backend/site/story-prominence.feature)."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.model import ItemSummary  # noqa: E402
from papyrus_content.projection.standard.config import standard_settings_from_mapping  # noqa: E402
from papyrus_content.projection.standard.entries import StandardEntry  # noqa: E402
from papyrus_content.projection.standard.prominence import choose_featured, plan_rows  # noqa: E402

AS_OF = date(2026, 12, 9)


def names(text: str) -> list[str]:
    return [part.strip().strip('"') for part in text.split(",") if part.strip() and part.strip() != "nothing"]


def story(row) -> StandardEntry:
    slug = row["slug"]
    published = (AS_OF - timedelta(days=int(row["days old"]))).isoformat()
    summary = ItemSummary(
        item_id=row["item id"] if "item id" in row.headings else f"item-{slug}", type="article", section=None, slug=slug, output_path=f"{slug}.html", version_number=1,
        title=slug, page_title=None, front_matter={}, aliases=(), published_at=published, lineage_id=f"lineage-{slug}",
    )
    return StandardEntry(
        summary=summary, section=None, key=slug, url=f"/{slug}/", title=slug, summary_text="", date=published,
        updated=row["updated"] if "updated" in row.headings else "", image=None, authors=(), type="article", canonical=None,
        feed_eligible=True, noindex=False, listed=True, tags=(), link=None, derived={},
    )


def settings_of(context):
    raw = getattr(context, "prominence_raw", None)
    return standard_settings_from_mapping({"site": {"name": "Test"}, "listings": {} if raw is None else {"prominence": raw}}).listings.prominence


@given("the prominence settings are")
def prominence_settings_text(context) -> None:
    context.prominence_raw = json.loads(context.text)


@given("the ranked Stories for prominence are")
def ranked_stories(context) -> None:
    context.ranked = [story(row) for row in context.table]
    context.stars = {}
    for row in context.table:
        if row["stars"].strip():
            context.stars[f"lineage-{row['slug']}"] = int(row["stars"])


@when('the "{kind}" block is chosen for prominence')
def block_is_chosen(context, kind: str) -> None:
    context.kind = kind
    context.settings = settings_of(context)
    context.fill = choose_featured(context.ranked, context.stars, context.settings, kind, AS_OF)


@when('the rows are planned for the "{kind}" block')
def rows_are_planned(context, kind: str) -> None:
    block_is_chosen(context, kind)
    slots = context.settings.slots_for(kind)
    context.plan = plan_rows(context.fill.lead, context.fill.feature, context.fill.minimum, stream_rows=slots.stream_rows, max_columns=context.settings.max_columns)


@when("the prominence settings are read")
def settings_are_read(context) -> None:
    context.error = None
    try:
        context.settings = settings_of(context)
    except ValueError as error:
        context.error = str(error)


@then("the lead is {expected}")
def lead_is(context, expected: str) -> None:
    assert [entry.slug for entry in context.fill.lead] == names(expected), [entry.slug for entry in context.fill.lead]


@then("the features are {expected}")
def features_are(context, expected: str) -> None:
    assert [entry.slug for entry in context.fill.feature] == names(expected), [entry.slug for entry in context.fill.feature]


@then("the stream is {expected}")
def stream_is(context, expected: str) -> None:
    assert [entry.slug for entry in context.fill.minimum] == names(expected), [entry.slug for entry in context.fill.minimum]


@then("nothing is featured")
def nothing_featured(context) -> None:
    assert context.fill.plain, (context.fill.lead, context.fill.feature)


@then("the whole ranked list is still the stream")
def stream_unchanged(context) -> None:
    assert context.fill.minimum == tuple(context.ranked)


@then("the planned rows are")
def planned_rows(context) -> None:
    actual = [(row.kind, ", ".join(entry.slug for entry in row.entries), "mirrored" if row.mirrored else "") for row in context.plan.rows]
    expected = [(row["row"], row["cards"], row["drawn"] if "drawn" in row.headings else "") for row in context.table]
    assert actual == expected, actual


@then("the reading order is {expected}")
def reading_order(context, expected: str) -> None:
    assert [entry.slug for entry in context.plan.entries] == names(expected), [entry.slug for entry in context.plan.entries]


@then("the unplaced stream cards are {expected}")
def unplaced(context, expected: str) -> None:
    assert [entry.slug for entry in context.plan.unplaced] == names(expected), [entry.slug for entry in context.plan.unplaced]


@then("no row has more than {limit:d} cards across")
def never_wider(context, limit: int) -> None:
    assert all(row.columns <= limit and len(row.entries) <= limit for row in context.plan.rows), [(row.kind, row.columns) for row in context.plan.rows]


@then('the prominence settings are refused naming "{key}"')
def refused(context, key: str) -> None:
    assert context.error and key in context.error, context.error


@then("the prominence settings are accepted")
def accepted(context) -> None:
    assert context.error is None, context.error


@then("the dwell windows are {five:d} days for five stars and {four:d} days for four stars")
def dwell_days(context, five: int, four: int) -> None:
    assert context.settings.dwell_days == {5: five, 4: four}, context.settings.dwell_days


@then('the "{kind}" block has {lead:d} lead, {feature:d} feature and {rows} stream rows')
def block_slots(context, kind: str, lead: int, feature: int, rows: str) -> None:
    slots = context.settings.slots_for(kind)
    assert (slots.lead, slots.feature, slots.stream_rows) == (lead, feature, None if rows == "unlimited" else int(rows)), slots


@then("the mode is {mode} and there are at most {columns:d} columns")
def mode_and_columns(context, mode: str, columns: int) -> None:
    assert (context.settings.mode, context.settings.max_columns) == (mode, columns)
