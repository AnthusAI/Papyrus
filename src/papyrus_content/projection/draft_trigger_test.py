from .draft_trigger import DRAFT_PREVIEW_TASK, draft_preview_task, needs_build, request_from_records

ROW = {"id": "s-v2", "lineageId": "s", "type": "article", "versionState": "current", "status": "draft", "slug": "a", "contentHash": "h1"}


def test_a_saved_story_version_asks_for_its_draft_page():
    assert draft_preview_task(None, ROW) == {"task": DRAFT_PREVIEW_TASK, "itemId": "s-v2", "lineageId": "s"}
    assert draft_preview_task(ROW, {**ROW, "contentHash": "h2"})["itemId"] == "s-v2"
    assert draft_preview_task(ROW, None)["itemId"] == "s-v2", "a deleted version: its page is taken down"


def test_changes_that_cannot_change_the_page_ask_for_nothing():
    assert draft_preview_task(ROW, {**ROW, "starRating": 4}) is None
    assert draft_preview_task(ROW, {**ROW, "versionState": "superseded"}) is None
    assert draft_preview_task(None, {**ROW, "type": "sub-task"}) is None
    assert draft_preview_task(None, None) is None


class Client:
    def __init__(self, rows):
        self.rows = rows

    def get_record(self, model, record_id):
        return self.rows.get((model, record_id))


def test_only_a_story_with_no_published_version_is_built():
    assert needs_build(Client({}), {"itemId": "s-v2", "lineageId": "s"})
    assert not needs_build(Client({("PublishedItem", "published-s"): {"id": "published-s"}}), {"itemId": "s-v2", "lineageId": "s"})


def test_the_feed_sends_one_task_per_record_and_reports_one_it_could_not_send():
    records = [{"dynamodb": {"SequenceNumber": "1", "NewImage": ROW}}, {"dynamodb": {"SequenceNumber": "2", "NewImage": {**ROW, "id": "t-v1", "lineageId": "t"}}},
               {"dynamodb": {"SequenceNumber": "3", "NewImage": {**ROW, "type": "sub-task"}}}]
    sent = []

    def send(payload):
        if payload["projectionTask"]["itemId"] == "t-v1":
            raise RuntimeError("throttled")
        sent.append(payload)

    failures = request_from_records(records, decode=lambda image: image, send=send, tenant_id="mom", failed=[])
    assert sent == [{"projectionTask": {"task": DRAFT_PREVIEW_TASK, "itemId": "s-v2", "lineageId": "s", "tenantId": "mom"}}]
    assert failures == [{"itemIdentifier": "2"}]
    assert request_from_records(records[:1], decode=lambda image: image, send=lambda payload: None, tenant_id=None, failed=[{"itemIdentifier": "1"}]) == [{"itemIdentifier": "1"}]


def test_the_content_actions_stream_asks_for_a_draft_page_only_on_a_site_that_serves_previews():
    import pytest

    from ..spime_publication_feed import request_draft_preview

    asked = []
    schedule = lambda task, reason: asked.append(task) or True   # noqa: E731
    assert request_draft_preview(None, ROW, schedule=schedule, wanted=lambda: True) and asked == [draft_preview_task(None, ROW)]
    assert not request_draft_preview(None, ROW, schedule=schedule, wanted=lambda: False) and len(asked) == 1
    assert not request_draft_preview(ROW, {**ROW, "starRating": 5}, schedule=schedule, wanted=lambda: True) and len(asked) == 1
    with pytest.raises(RuntimeError, match="not queued"):
        request_draft_preview(None, ROW, schedule=lambda task, reason: False, wanted=lambda: True)
