from __future__ import annotations

from behave import given, then

from papyrus_content.projection.model import ItemSummary
from papyrus_content.projection.standard.entries import page_times


def _summary(published: str, version: int, live: str) -> ItemSummary:
    return ItemSummary(item_id="a-v1", type="article", section="articles", slug="a", output_path="articles/a.md", version_number=version, title="a",
                       page_title=None, front_matter={}, aliases=(), published_at=published, version_published_at=live)


@given('a Story published on "{published}" whose newest public version went live on "{live}"')
def step_corrected(context, published, live):
    context.summary, context.front_matter = _summary(published, 3, live), {}


@given('a Story published on "{published}" that has only one version')
def step_single(context, published):
    context.summary, context.front_matter = _summary(published, 1, published), {}


@given('a Story published on "{published}" whose front matter says it was updated on "{day}"')
def step_front_matter(context, published, day):
    context.summary, context.front_matter = _summary(published, 1, published), {"updated": day}


@then('the page says it was published at "{published}" and modified at "{modified}"')
def step_page_times(context, published, modified):
    assert page_times(context.summary, context.front_matter, published[:10]) == (published, modified)
