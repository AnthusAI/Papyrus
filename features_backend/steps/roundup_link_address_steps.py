"""A roundup links each Story at the address the site's URL settings give it (features_backend/announcements/roundup-link-address.feature, PPY-8086a8)."""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.newsletter.issues_test import DAY, EDITOR, rig_context  # noqa: E402
from papyrus_content.story_address import SiteAddresses  # noqa: E402
from papyrus_content.story_public_id import story_public_id  # noqa: E402

ORIGIN = "https://news.example.com"


def close_rig(context) -> None:
    manager = getattr(context, "rig_manager", None)
    if manager is not None:
        manager.__exit__(None, None, None)
        context.rig_manager = None


def site(context, urls: dict | None) -> None:
    context.rig_manager = rig_context()
    context.rig = context.rig_manager.__enter__()
    context.add_cleanup(close_rig, context)
    settings = dataclasses.replace(context.rig.settings, addresses=None if urls is None else SiteAddresses.from_urls(urls))
    context.rig.settings = context.rig.service.settings = settings


@given('a roundup site whose URL settings serve Articles at "/articles/<slug>/"')
def articles_by_slug(context) -> None:
    site(context, {"style": "directory", "types": {"article": {"base": "articles"}}})


@given('a roundup site whose URL settings serve Articles at "/articles/<id>/<slug>/"')
def articles_by_id(context) -> None:
    site(context, {"style": "directory", "storyAddress": "id", "types": {"article": {"base": "articles"}}})


@given('a roundup site whose URL settings declare the section "security" at "/security/<slug>/" and serve Articles at "/articles/<slug>/"')
def security_section(context) -> None:
    site(context, {"style": "directory", "types": {"article": {"base": "articles"}}, "sections": {"security": {"base": "security"}}})


@given('a roundup site whose URL settings declare only the section "security" and no Story types')
def only_security(context) -> None:
    site(context, {"style": "directory", "sections": {"security": {"base": "security"}}})


@given("a roundup site whose function was not given the site's URL settings")
def no_settings(context) -> None:
    site(context, None)


def publish(context, slug: str, section: str) -> None:
    context.rig.content.publish(slug=slug, title=slug.replace("-", " ").title(), section=section, at=context.rig.now - DAY)


def draft(context, manual: bool) -> None:
    created = context.rig.call("issue_create_draft", EDITOR, listId="weekly") if manual else context.rig.task("assemble-roundup", listId="weekly")
    context.created = created
    context.draft = context.rig.words(created["issueId"]) if "issueId" in created else ""


@when('the Article "{slug}" in the section "{section}" is published and the roundup is drafted')
def one_article(context, slug: str, section: str) -> None:
    publish(context, slug, section)
    draft(context, manual=False)


@when('the Article "{first}" in the section "{first_section}" and the Article "{second}" in the section "{second_section}" are published and the roundup is drafted')
def two_articles(context, first: str, first_section: str, second: str, second_section: str) -> None:
    publish(context, first, first_section)
    publish(context, second, second_section)
    draft(context, manual=False)


@when('the Article "{slug}" in the section "{section}" is published and the roundup is assembled manually')
def one_article_manual(context, slug: str, section: str) -> None:
    publish(context, slug, section)
    draft(context, manual=True)


@then('the draft links "{slug}" to "{url}"')
def links_to(context, slug: str, url: str) -> None:
    assert f"]({url})" in context.draft, context.draft


@then('the draft links "{slug}" to its id address under "{prefix}"')
def links_to_id(context, slug: str, prefix: str) -> None:
    row = next(row for row in context.rig.content.published if row["slug"] == slug)
    public_id = story_public_id(row, None)
    assert f"]({prefix}{public_id}/{slug}/)" in context.draft, context.draft


@then('no address under "{segment}" appears in the draft')
def no_segment(context, segment: str) -> None:
    assert f"{ORIGIN}{segment}" not in context.draft, context.draft


@then('the draft has no link to "{slug}"')
def no_link(context, slug: str) -> None:
    assert f"/{slug}" not in context.draft.replace(f"- {slug.replace('-', ' ').title()}", ""), context.draft


@then('the draft\'s Left out section names "{slug}" without a link and says "{reason}"')
def left_out_unlinked(context, slug: str, reason: str) -> None:
    title = slug.replace("-", " ").title()
    left = context.draft.split("## Left out")[1]
    line = next(line for line in left.splitlines() if title in line)
    assert "](" not in line and reason in line, line


@then("the issue carries {count:d} {noun:w}")
def carries(context, count: int, noun: str) -> None:
    assert context.created.get("items") == count, context.created
