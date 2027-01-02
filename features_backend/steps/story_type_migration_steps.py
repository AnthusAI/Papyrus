"""A site moves its published Stories in some sections to a new Story type (features_backend/site/story-type-migration.feature)."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import type_migration  # noqa: E402
from papyrus_content.projection.standard.config import standard_settings_from_mapping  # noqa: E402
from papyrus_content.story_types import story_types_from_mapping  # noqa: E402

SITE = {"name": "Example", "productionUrl": "https://example.org"}
UPDATED_AT = "2026-03-02T09:00:00.000Z"


def _published(slug: str, section: str) -> dict:
    return {"id": f"published-item-{slug}", "sourceItemId": f"item-{slug}", "itemLineageId": f"item-{slug}", "versionNumber": 1, "type": "article",
            "status": "published", "typeStatus": "article#published", "language": "en", "languageGroupId": f"item-{slug}", "slug": slug, "section": section,
            "title": slug.title(), "bodyMarkus": "Body.\n", "aliases": [], "publishedAt": "2026-03-01T00:00:00Z", "updatedAt": UPDATED_AT,
            "metadata": {"frontMatterYaml": f"title: {slug.title()}\ndate: 2026-03-01\n"}}


def _version(slug: str, section: str, number: int, state: str, status: str) -> dict:
    return {"id": f"item-{slug}" + ("" if number == 1 else f"-v{number}"), "lineageId": f"item-{slug}", "versionNumber": number, "versionState": state,
            "type": "article", "status": status, "typeStatus": f"article#{status}", "slug": slug, "section": section, "updatedAt": UPDATED_AT}


class _Store:
    def __init__(self, rows: dict[str, dict[str, dict]]):
        self.rows = rows
        self.writes: list[tuple[str, dict]] = []

    def get_record(self, model: str, record_id: str):
        row = self.rows.get(model, {}).get(record_id)
        return copy.deepcopy(row) if row else None

    def update_record(self, model: str, payload: dict) -> None:
        self.writes.append((model, payload))
        self.rows[model][payload["id"]].update(payload)


def _settings(context, urls: dict, types: list[str]):
    mapping = {"site": SITE, "storyTypes": {"types": types}, "listings": {"types": types}, "urls": {"style": "directory", **urls}}
    return standard_settings_from_mapping(mapping), story_types_from_mapping(mapping).offered


@given('a site whose sections "{first}" and "{second}" are declared, and whose Story types are "{types}"')
def site(context, first: str, second: str, types: str) -> None:
    context.urls = {"sections": {first: {"base": first}, second: {"base": second}}}
    context.types = [name.strip() for name in types.split(",")]


@given('two articles published in "{section}", one with a draft, and one article published in "{other}"')
def stories(context, section: str, other: str) -> None:
    context.published = [_published("one", section), _published("two", section), _published("essay", other)]
    context.versions = {
        "item-one": [_version("one", section, 1, "superseded", "published"), _version("one", section, 2, "current", "published"),
                     _version("one", section, 3, "draft", "draft")],
        "item-two": [_version("two", section, 1, "current", "published")],
        "item-essay": [_version("essay", other, 1, "current", "published")],
    }
    rows = {"PublishedItem": {row["id"]: row for row in context.published}, "Item": {}}
    for versions in context.versions.values():
        rows["Item"].update({row["id"]: row for row in versions})
    context.store = _Store(copy.deepcopy(rows))


def _plan(context, to_type: str, section: str, settings_and_types) -> None:
    settings, offered = settings_and_types
    context.plan = type_migration.plan_for(site="example", from_type="article", to_type=to_type, sections=[section], published=context.published,
                                           versions=context.versions, settings=settings, offered_types=offered)


@when('the type migration from "article" to "{to_type}" in "{section}" is planned against the site\'s configuration')
def plan_checked(context, to_type: str, section: str) -> None:
    _plan(context, to_type, section, _settings(context, context.urls, context.types))


@when('the type migration from "article" to "{to_type}" in "{section}" is planned against a configuration that gives releases their own base and no "{gone}" section')
def plan_moving(context, to_type: str, section: str, gone: str) -> None:
    urls = {"types": {"release": {"base": "releases"}}, "sections": {name: value for name, value in context.urls["sections"].items() if name != gone}}
    _plan(context, to_type, section, _settings(context, urls, context.types))


@when('the type migration from "article" to "{to_type}" in "{section}" is planned against a configuration that does not list releases')
def plan_unlisted(context, to_type: str, section: str) -> None:
    mapping = {"site": SITE, "storyTypes": {"types": context.types}, "listings": {"types": ["article"]}, "urls": {"style": "directory", **context.urls}}
    _plan(context, to_type, section, (standard_settings_from_mapping(mapping), story_types_from_mapping(mapping).offered))


@when('the type migration from "article" to "{to_type}" in "{section}" is planned with no configuration')
def plan_unchecked(context, to_type: str, section: str) -> None:
    _plan(context, to_type, section, (None, ()))


@then('the plan changes {stories:d} Stories in "{section}": {items:d} Item rows and {published:d} published rows')
def plan_counts(context, stories: int, section: str, items: int, published: int) -> None:
    assert context.plan["stories"] == stories and context.plan["storiesBySection"] == {section: stories}, context.plan["storiesBySection"]
    assert context.plan["rowsByModel"] == {"Item": items, "PublishedItem": published}, context.plan["rowsByModel"]
    assert "dry run: nothing is written" in type_migration.render(context.plan)


@then('the Story in "{section}" is not in the plan')
def other_section(context, section: str) -> None:
    assert all(change["section"] != section for change in context.plan["changes"])


@then("the superseded versions are kept as history")
def history(context) -> None:
    assert context.plan["kept"] == {"superseded version left as history": 1}, context.plan["kept"]
    assert "item-one" not in {change["id"] for change in context.plan["changes"]}


@then("no page moves, so the plan is not blocked")
def not_blocked(context) -> None:
    assert context.plan["ok"] and context.plan["blocked"] == 0
    assert all(change["urlBefore"] == change["urlAfter"] and change["urlBefore"] != ["no page"] for change in context.plan["changes"])


@when("the type plan is applied")
def apply(context) -> None:
    context.written = type_migration.apply_plan(context.plan, context.store)


@then('the {count:d} rows of the 2 Stories are of type "{to_type}" with the matching type and status key')
def applied(context, count: int, to_type: str) -> None:
    assert context.written == count, context.written
    for model, payload in context.store.writes:
        row = context.store.rows[model][payload["id"]]
        assert row["type"] == to_type and row["typeStatus"] == f"{to_type}#{row['status']}", row
    assert context.store.rows["Item"]["item-one"]["type"] == "article"
    assert context.store.rows["PublishedItem"]["published-item-essay"]["type"] == "article"


@then("each row keeps its update time")
def update_times(context) -> None:
    assert all(payload["updatedAt"] == UPDATED_AT for _model, payload in context.store.writes)


@then("applying the type plan again updates nothing")
def again(context) -> None:
    assert type_migration.apply_plan(context.plan, context.store) == 0


@then('the plan has the problem that "{to_type}" is not one of the site\'s Story types')
def problem(context, to_type: str) -> None:
    assert any(to_type in problem and "Story types" in problem for problem in context.plan["problems"]), context.plan["problems"]


@then("applying the type plan is refused")
def refused(context) -> None:
    try:
        type_migration.apply_plan(context.plan, context.store)
    except SystemExit:
        return
    raise AssertionError("the plan was applied")


@then("the type plan is blocked and applying it is refused")
def blocked(context) -> None:
    assert context.plan["blocked"] >= 1 and not context.plan["ok"], context.plan
    refused(context)
