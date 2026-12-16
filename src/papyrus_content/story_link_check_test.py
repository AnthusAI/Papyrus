"""Links in a Story's text to the site's own Stories (features_backend/stories/lens-check.feature has the end to end scenarios)."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))

from fake_client import FakeAuthoringClient  # noqa: E402
from papyrus_content import story_link_check as links  # noqa: E402
from papyrus_content.story_address import SiteAddresses  # noqa: E402
from papyrus_content.story_public_id import computed_public_id  # noqa: E402

URLS = {"storyAddress": "id", "style": "directory", "types": {"article": {"base": "articles"}, "post": {"base": "posts"}, "wiki_page": {"base": "wiki"}}}
ADDRESSES = SiteAddresses.from_urls(URLS)
GAP = links.Target("lineage-gap", "4e4f510b", "article", None, "the-comprehension-gap", True)
DRAFT = links.Target("lineage-draft", "aaaa1111", "article", None, "a-draft", False)


class Stories:
    def __init__(self, *rows):
        self.rows = rows

    def by_public_id(self, public_id):
        return next((row for row in self.rows if row.public_id == public_id), None)

    def by_slug(self, slug):
        return [row for row in self.rows if row.slug == slug]


def judged(text, *rows, origin=None, addresses=ADDRESSES):
    return links.check_links(links.links_in(text), addresses, Stories(*rows), origin=origin)


def test_a_link_by_the_id_of_a_published_story_passes_whatever_the_slug():
    assert judged("[a](/articles/4e4f510b/the-comprehension-gap/) [b](/articles/4e4f510b/an-old-slug/) [c](/articles/4e4f510b/)", GAP) == []


def test_a_link_with_no_id_names_the_one_story_that_has_the_slug():
    [problem] = judged("See [it](/articles/the-comprehension-gap/).", GAP)
    assert problem["problem"] == links.NO_ID and problem["right"] == "/articles/4e4f510b/the-comprehension-gap/" and problem["line"] == 1


def test_a_link_with_no_id_and_two_stories_with_the_slug_names_none():
    other = links.Target("lineage-other", "bbbb2222", "article", None, "the-comprehension-gap", True)
    [problem] = judged("[it](/articles/the-comprehension-gap/)", GAP, other)
    assert problem["problem"] == links.NO_ID and problem["right"] is None and "lineage-gap" in problem["detail"] and "lineage-other" in problem["detail"]


def test_a_link_with_no_id_to_a_slug_nobody_has_or_nobody_published():
    [ghost] = judged("[it](/posts/anthropic-14-day-wait-frontier-models/)", GAP)
    assert ghost["problem"] == links.NO_SUCH_SLUG and ghost["right"] is None
    [unpublished] = judged("[it](/articles/a-draft/)", DRAFT)
    assert unpublished["problem"] == links.NOT_PUBLISHED and unpublished["right"] is None


def test_an_id_no_published_story_has_is_a_dead_page():
    [unknown] = judged("[it](/articles/cccc3333/x/)", GAP)
    assert unknown["problem"] == links.UNKNOWN_ID
    [unpublished] = judged("[it](/articles/aaaa1111/a-draft/)", DRAFT)
    assert unpublished["problem"] == links.NOT_PUBLISHED


def test_an_id_under_the_wrong_base_names_where_the_story_lives():
    [problem] = judged("[it](/posts/4e4f510b/the-comprehension-gap/)", GAP)
    assert problem["problem"] == links.WRONG_BASE and problem["right"] == "/articles/4e4f510b/the-comprehension-gap/"


@pytest.mark.parametrize("text", [
    "[index](/articles/) [other](/about/) [elsewhere](https://other.example.org/articles/x/) [mail](mailto:a@b.c) [anchor](#top)",
    "[wiki](/wiki/some-concept/)",   # a wiki page is served by its slug
    "![a picture](/articles/the-comprehension-gap/cover.png)",
    "```\n[code](/articles/the-comprehension-gap/)\n```",
])
def test_what_is_not_a_link_to_a_story_page_is_not_judged(text):
    assert judged(text, GAP) == []


def test_an_address_on_the_sites_own_origin_is_one_of_its_pages():
    text = "[it](https://news.example.org/articles/the-comprehension-gap/)"
    assert judged(text, GAP) == []   # without the origin it is another site's page
    assert [row["problem"] for row in judged(text, GAP, origin="https://news.example.org")] == [links.NO_ID]


def test_a_site_not_addressed_by_id_is_not_judged():
    assert judged("[it](/articles/the-comprehension-gap/)", GAP, addresses=SiteAddresses.from_urls({"types": {"article": {"base": "articles"}}})) == []
    assert links.check_links(links.links_in("[it](/articles/x/)"), None, Stories()) == []


def _client():
    gap = computed_public_id("lineage-gap")
    return gap, FakeAuthoringClient({
        "PublicIdClaim": [{"id": gap, "publicId": gap, "languageGroupId": "lineage-gap", "itemLineageId": "lineage-gap"}],
        "PublishedItem": [{"id": "published-lineage-gap", "itemLineageId": "lineage-gap", "type": "article", "slug": "the-comprehension-gap", "section": None,
                           "metadata": json.dumps({}), "languageGroupId": "lineage-gap"}],
        "Item": [{"id": "lineage-gap-v1", "lineageId": "lineage-gap", "versionNumber": 1, "versionState": "current", "slug": "the-comprehension-gap", "type": "article",
                  "stage": "published", "bodyMarkus": "Body."},
                 {"id": "lineage-new-v1", "lineageId": "lineage-new", "versionNumber": 1, "versionState": "current", "slug": "not-published-yet", "type": "article", "stage": "review"}],
    })


def test_the_client_lookup_reads_claims_published_rows_and_the_slug_index_only():
    from papyrus_content.publishing import PUBLISHED_ID_PREFIX

    gap, client = _client()
    assert PUBLISHED_ID_PREFIX == "published-"
    lookup = links.ClientLookup(client)
    found = lookup.by_public_id(gap)
    assert found is not None and found.published and found.slug == "the-comprehension-gap" and found.public_id == gap
    assert lookup.by_public_id("00000000") is None
    assert [target.lineage for target in lookup.by_slug("the-comprehension-gap")] == ["lineage-gap"]
    [new] = lookup.by_slug("not-published-yet")
    assert new.lineage == "lineage-new" and not new.published


def test_the_audit_lists_each_bad_link_with_its_line_and_the_right_address():
    gap, client = _client()
    body = f"Intro.\n\nSee [one](/articles/the-comprehension-gap/) and [two](/articles/{gap}/x/) and [three](/articles/dddd4444/y/).\n"
    client.update_record("Item", {"id": "lineage-gap-v1", "bodyMarkus": body})
    found = links.audit_text_links(client, ["lineage-gap"], URLS)
    assert [(row["problem"], row["relationId"]) for row in found] == [("text link: no id", "line 3"), ("text link: no Story has this id", "line 3")]
    assert f"/articles/{gap}/the-comprehension-gap/" in found[0]["detail"]
    assert links.audit_text_links(client, ["lineage-gap"], None) == []


def test_a_slug_that_a_story_changed_still_names_that_story_unless_another_has_it_now():
    gap, client = _client()
    client.upsert("Item", {"id": "lineage-gap-v0", "lineageId": "lineage-gap", "versionNumber": 0, "versionState": "superseded", "slug": "old-slug", "type": "article", "stage": "published"})
    client.upsert("Item", {"id": "lineage-new-v0", "lineageId": "lineage-new", "versionNumber": 0, "versionState": "superseded", "slug": "the-comprehension-gap", "type": "article", "stage": "review"})
    lookup = links.ClientLookup(client)
    assert [target.lineage for target in lookup.by_slug("old-slug")] == ["lineage-gap"]
    assert [target.lineage for target in lookup.by_slug("the-comprehension-gap")] == ["lineage-gap"]   # the Story that has it now, not the one that had it once
