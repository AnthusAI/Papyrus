"""Steps of announcement-link-address.feature: the X post's link from the site's URL settings (PPY-8086a8)."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

for entry in (Path(__file__).resolve().parents[2] / "src", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import post  # noqa: E402
from papyrus_content.announcements.eligibility import load_story  # noqa: E402

from announcements_steps import ORIGIN, site_addresses, story, wake, x_row_fresh, x_rows  # noqa: E402

MOM_URLS = {"style": "directory", "types": {"post": {"base": "posts", "label": "Posts"}, "article": {"base": "articles", "label": "Articles"}}}


@given('the site\'s URL settings serve Posts at "/posts/<slug>/" and Articles at "/articles/<slug>/"')
def _mom_urls(context):
    context.site_urls = dict(MOM_URLS)


@given('the site\'s URL settings serve Articles at "/articles/<id>/<slug>/"')
def _id_urls(context):
    context.site_urls = {**MOM_URLS, "storyAddress": "id"}


@given('the site\'s URL settings declare only the section "security" and no Story types')
def _section_only(context):
    context.site_urls = {"style": "directory", "sections": {"security": {}}}


@given("the announce agent was not given the site's URL settings")
def _no_urls(context):
    context.no_site_urls = True


@given("the site's sitemap does not list the Story yet")
def _no_sitemap(context):
    # Drafting reads no sitemap at all; a sitemap that fails here would show a step that still asks for one.
    def unreachable(url):
        raise AssertionError(f"drafting read the sitemap {url}; the address must come from the URL settings")

    from papyrus_content.announcements import public_paths

    original = public_paths.fetch_text
    public_paths.fetch_text = unreachable
    context.add_cleanup(lambda: setattr(public_paths, "fetch_text", original))


@when('a {stars:d}-star {kind} in the section "{section}" is published')
def _published_in(context, stars, kind, section):
    story(context, stars=stars, story_type=kind.lower(), section=section)
    wake(context)


def _expected(context, address: str) -> str:
    facts = load_story(context.backend, context.lineage, addresses=site_addresses(context))
    return address.replace("<slug>", facts.slug).replace("<id>", facts.public_id)


@then('the post in the Delivery\'s words links to "{address}" with the announcement\'s tags')
def _links_to(context, address):
    assert context.failure is None, context.failure
    words = context.deliveries.text(x_row_fresh(context))
    link = post.tagged_link(_expected(context, address))
    assert link in words, (link, words)
    assert words.count(ORIGIN + "/") == 1, words


@then('no address under "{segment}" appears in the words')
def _not_under(context, segment):
    assert segment not in context.deliveries.text(x_row_fresh(context))


@then("nothing is drafted for X")
def _nothing_drafted(context):
    assert context.failure is None, context.failure
    assert not x_rows(context), x_rows(context)
    assert not context.model_calls, context.model_calls


@then('the wake says "{words}"')
def _wake_says(context, words):
    held = context.considered.prepared.held
    assert held.code == "no_address" and words in held.reason, held


@then('the run fails saying "{words}"')
def _run_fails(context, words):
    # A run that has no URL settings and no sitemap entry fails visibly (Today shows the error); it does not hold the post and wait.
    from papyrus_content.announcements.x_announce import MissingUrlSettings

    assert isinstance(context.failure, MissingUrlSettings) and words in str(context.failure), context.failure
    assert not x_rows(context) and not context.model_calls, (x_rows(context), context.model_calls)
