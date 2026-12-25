from __future__ import annotations

from types import SimpleNamespace

import pytest

from papyrus_content.page_refresh.service import RefreshError, RefreshService
from papyrus_content.projection.source import PublishedContentSource


class CountingClient:
    tenant_id = None

    def __init__(self, published_ids: frozenset[str] = frozenset()) -> None:
        self.listing_reads = 0
        self.record_reads: list[str] = []
        self.published_ids = published_ids

    def list_published_item_summaries(self) -> list[dict]:
        self.listing_reads += 1
        return []

    def get_record(self, model_name: str, record_id: str):
        self.record_reads.append(f"{model_name}:{record_id}")
        return {"id": record_id} if model_name == "PublishedItem" and record_id in self.published_ids else None


def service_over(client: CountingClient) -> tuple[RefreshService, PublishedContentSource]:
    source = PublishedContentSource(client)
    context = SimpleNamespace(source=source, projector=SimpleNamespace(), invalidate=None)
    return RefreshService(distribution_id=None, context=lambda: context), source


@pytest.mark.parametrize("operation", ["refresh_story", "update_live"])
def test_refreshing_a_draft_says_at_once_that_only_published_stories_can_be_refreshed(operation):
    client = CountingClient()
    service, _source = service_over(client)
    with pytest.raises(RefreshError) as refused:
        getattr(service, operation)("a-draft-lineage")
    assert refused.value.code == "not_published"
    assert "Only a published Story" in str(refused.value)
    assert client.listing_reads == 0
    assert len(client.record_reads) <= 2


def test_rerendering_a_draft_story_is_refused_before_the_site_is_read():
    client = CountingClient()
    service, _source = service_over(client)
    with pytest.raises(RefreshError) as refused:
        service.rerender("story", lineage="a-draft-lineage")
    assert refused.value.code == "not_published" and client.listing_reads == 0


def test_the_site_is_read_once_for_all_the_steps_of_an_operation_on_one_story_and_the_check_for_a_late_publish_still_reads_anew():
    client = CountingClient()
    source = PublishedContentSource(client)
    source.hold_site_index()
    source.site_index()
    source.site_index()
    source.site_index()
    assert client.listing_reads == 1
    source.fresh_site_index()
    assert client.listing_reads == 2
    source.release_site_index()
    source.site_index()
    source.site_index()
    assert client.listing_reads == 4   # nothing is kept once the operation is over
