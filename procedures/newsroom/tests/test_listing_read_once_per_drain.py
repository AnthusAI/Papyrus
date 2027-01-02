from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.projection.source import PublishedContentSource  # noqa: E402


class CountingClient:
    tenant_id = None

    def __init__(self) -> None:
        self.listing_reads = 0

    def list_published_item_summaries(self) -> list[dict]:
        self.listing_reads += 1
        return []


def one_build(source: PublishedContentSource, requested_at: float, memo) -> tuple:
    """What a Story's build reads from the listing: the index at its start, and the converge check that nothing was published while it drew."""
    source.listing_memo, source.listing_needed_since = memo, requested_at
    source.site_index()
    source.fresh_site_index()
    return source.listing_memo


def a_drain_of(builds: int, *, hand_listing_on: bool) -> int:
    client = CountingClient()
    memo = None
    for _build in range(builds):
        memo = one_build(PublishedContentSource(client), requested_at=0.0, memo=memo if hand_listing_on else None)
    return client.listing_reads


def test_without_handing_the_listing_on_every_build_reads_it_twice():
    assert a_drain_of(8, hand_listing_on=False) == 16


def test_with_the_listing_handed_on_a_drain_reads_it_once_per_build_and_the_first_build_twice():
    assert a_drain_of(8, hand_listing_on=True) == 9


def test_a_story_asked_for_after_the_remembered_read_began_reads_the_listing_again():
    client = CountingClient()
    memo = one_build(PublishedContentSource(client), requested_at=0.0, memo=None)
    reads_after_first_build = client.listing_reads
    asked_after_the_read = memo[0] + 1.0
    one_build(PublishedContentSource(client), requested_at=asked_after_the_read, memo=memo)
    assert client.listing_reads - reads_after_first_build == 2


def test_the_check_that_nothing_was_published_meanwhile_is_never_answered_from_memory():
    client = CountingClient()
    source = PublishedContentSource(client)
    source.site_index()
    source.fresh_site_index()
    source.fresh_site_index()
    assert client.listing_reads == 3


def test_the_drain_hands_a_stories_build_the_last_listing_with_the_time_its_job_was_asked_for():
    from types import SimpleNamespace

    sys.path.insert(0, str(REPO_ROOT / "procedures/newsroom/tests"))
    from procedures.newsroom.tests.test_publish_jobs import handler  # noqa: E402

    source = SimpleNamespace(listing_memo=None, listing_needed_since=None)
    jobs = SimpleNamespace(requested_at=lambda item_ids: {"story-1": 50.0})
    handler.hand_listing_to(SimpleNamespace(source=source), jobs, "story-1", (60.0, []))
    assert (source.listing_memo, source.listing_needed_since) == ((60.0, []), 50.0)
    other = SimpleNamespace(listing_memo=None, listing_needed_since=None)
    handler.hand_listing_to(SimpleNamespace(source=other), jobs, handler.ITEM_PAGES_JOB, (60.0, []))
    assert other.listing_memo is None


class ChangingClient:
    tenant_id = None

    def __init__(self) -> None:
        self.rows = [{"id": "story-x", "title": "Old title"}]

    def list_published_item_summaries(self) -> list[dict]:
        return list(self.rows)


def test_a_story_retitled_or_unpublished_during_a_drain_is_not_listed_the_old_way_by_later_builds():
    client = ChangingClient()
    first_build = PublishedContentSource(client)
    first_build.listing_needed_since = 0.0
    assert first_build._listing_rows() == [{"id": "story-x", "title": "Old title"}]
    remembered = first_build.listing_memo
    client.rows = [{"id": "story-x", "title": "New title"}]
    asked_after_the_change = remembered[0] + 10.0

    earlier_request = PublishedContentSource(client)
    earlier_request.listing_memo, earlier_request.listing_needed_since = remembered, 0.0
    assert earlier_request._listing_rows()[0]["title"] == "Old title"   # may use the remembered listing ...
    assert earlier_request.fresh_site_index() is not None               # ... but its own check reads anew,
    assert earlier_request.listing_memo[1][0]["title"] == "New title"   # and what the next build is handed is the new listing

    the_story_itself = PublishedContentSource(client)
    the_story_itself.listing_memo, the_story_itself.listing_needed_since = remembered, asked_after_the_change
    assert the_story_itself._listing_rows()[0]["title"] == "New title"

    client.rows = []
    unpublished = PublishedContentSource(client)
    unpublished.listing_memo, unpublished.listing_needed_since = earlier_request.listing_memo, earlier_request.listing_memo[0] + 10.0
    assert unpublished._listing_rows() == []
