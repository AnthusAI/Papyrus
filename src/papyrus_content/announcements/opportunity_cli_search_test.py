"""The command-line Opportunities search: the request it sends and the answer it prints (PPY-676294). The server's rules are in features_backend/announcements/opportunities-connected.feature."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest

from papyrus_content.images.handlers import ImageOperationError

from . import handlers, opportunity_search
from .x_account import AnnouncementError

REQUEST_ID = str(UUID(int=1))
NOW = datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc)
ANSWER = {"ok": True, "runId": "run-1", "capture": {"independent audit": {"data": [
    {"id": "100", "conversation_id": "100", "created_at": "2026-12-13T14:00:00Z", "text": "Can we get an independent audit?",
     "entities": {"urls": [{"expanded_url": "https://short.example/x", "unwound_url": "https://example.test/report"}]}},
    {"id": "not-an-id", "text": "dropped"}], "meta": {"result_count": 2, "more_available": True}}},
    "receipt": {"postsReturnedByX": 2, "usersReturnedByX": 1, "publicPosts": 2, "reservedUsd": "0.150", "reservedThisCycleUsd": "0.15", "estimatedUsd": "0.030", "extra": "x"}}


class Functions:
    def __init__(self, answer=ANSWER, refusal=None):
        self.sent, self.answer, self.refusal = [], answer, refusal

    def search_opportunities(self, payload):
        self.sent.append(payload)
        if self.refusal:
            raise self.refusal
        return self.answer


class Services:
    def __init__(self, functions):
        self.control = type("Control", (), {"settings": functions})()


def run(functions, **arguments):
    from unittest.mock import patch

    with patch.object(handlers, "_publication", return_value="site"):
        return handlers.opportunities_search(None, {"reference": "reference-1", "query": " independent audit ", **arguments}, None, Services(functions))


def test_the_command_sends_one_bounded_request_with_a_request_id_and_returns_exact_links():
    functions = Functions()
    outcome = run(functions)
    sent = functions.sent[0]
    assert sent["maxResults"] == 10 and sent["referenceId"] == "reference-1" and len(sent["requestId"]) == 36 and sent["query"] == " independent audit "
    result = outcome.result
    assert result["posts"] == [{"id": "100", "url": "https://x.com/i/web/status/100", "text": "Can we get an independent audit?", "conversationId": "100",
                                "createdAt": "2026-12-13T14:00:00Z", "links": ["https://example.test/report"]}]
    assert result["moreAvailable"] is True and "extra" not in result["receipt"] and result["runId"] == "run-1"


def test_a_search_without_a_reference_sends_none():
    functions = Functions()
    from unittest.mock import patch

    with patch.object(handlers, "_publication", return_value="site"):
        handlers.opportunities_search(None, {"query": "any topic"}, None, Services(functions))
    assert "referenceId" not in functions.sent[0] and len(functions.sent[0]["requestId"]) == 36


def test_a_given_request_id_is_sent_as_it_is():
    functions = Functions()
    run(functions, requestId=REQUEST_ID)
    assert functions.sent[0]["requestId"] == REQUEST_ID


def test_a_refusal_keeps_its_code():
    with pytest.raises(ImageOperationError) as caught:
        run(Functions(refusal=AnnouncementError("search_replayed", "Already admitted.")))
    assert caught.value.code == "search_refused" and caught.value.details == {"code": "search_replayed"}


@pytest.mark.parametrize("row, ok", [
    ({"starRating": 4, "curationStatusUpdatedAt": (NOW - timedelta(days=29)).isoformat()}, True),
    ({"starRating": Decimal("5"), "curationStatusUpdatedAt": (NOW - timedelta(days=1)).isoformat().replace("+00:00", "Z")}, True),
    ({"starRating": 3, "curationStatusUpdatedAt": NOW.isoformat()}, False),
    ({"starRating": None, "curationStatusUpdatedAt": NOW.isoformat()}, False),
    ({"starRating": 5, "curationStatusUpdatedAt": (NOW - timedelta(days=400)).isoformat()}, True),   # no age limit
    ({"starRating": 5}, True),
    ({"starRating": "5"}, False),
])
def test_only_a_four_or_five_star_reference_is_searched_for(row, ok):
    if ok:
        opportunity_search.check_reference(row, NOW)
    else:
        with pytest.raises(AnnouncementError) as caught:
            opportunity_search.check_reference(row, NOW)
        assert caught.value.code == "opportunity_reference_unavailable"


@pytest.mark.parametrize("change", [{"requestId": "not-a-uuid"}, {"requestId": 5}, {"requestId": None}, {"referenceId": 7}, {"referenceId": ""}])
def test_a_search_needs_a_uuid_request_id_and_an_optional_text_reference(change):
    payload = {"query": "q", "maxResults": 10, "referenceId": "r", "requestId": REQUEST_ID, **change}
    with pytest.raises(AnnouncementError):
        opportunity_search.search_request_fields(payload)


def test_the_request_fields_come_off_the_payload_and_the_reference_is_optional():
    payload = {"query": "q", "maxResults": 10, "requestId": REQUEST_ID}
    assert opportunity_search.search_request_fields(payload) == (REQUEST_ID, None)
    assert payload == {"query": "q", "maxResults": 10}
