"""The runner's Broadcaster hands each call to the site's broadcast function, and the function's answers come back as the in-process Broadcaster's results and errors."""
from __future__ import annotations

import pytest

from papyrus_content.announcements.caducus_x import SubmitRefused
from papyrus_content.announcements.channel import DeliveryView
from papyrus_content.announcements.records import RecordError
from papyrus_content.announcements.remote_broadcaster import (
    RemoteBroadcaster,
    function_name_for,
)
from papyrus_content.notifications.handler import broadcast_with

SITE_FUNCTION = function_name_for("machines-on-machines")


class BroadcasterAtTheSite:
    def __init__(self, refuse_submit=False):
        self.submitted, self.refuse_submit = [], refuse_submit

    def submit(self, *, account_id, event_id, text, url, image=None, image_required=False):
        if self.refuse_submit:
            raise SubmitRefused(f"Caducus refused the announcement {event_id}: paused.")
        self.submitted.append((account_id, event_id, text, url, image, image_required))

    def delivery(self, event_id):
        return DeliveryView(status="sent", post_id="1900", cost="0.20", attempts=1) if event_id == "known" else None

    def recent_count(self, *, account_id, query):
        if query == "#Refused":
            raise RecordError("X hashtag activity for #Refused was not counted: paused.")
        return 1200

    def withdraw(self, event_id, *, by):
        if event_id != "known":
            raise RecordError(f"Caducus has no delivery for {event_id}, so there is no post to delete.")
        return DeliveryView(status="withdrawn", post_id="1900", withdrawn_by=by)


class SiteRuntime:
    def __init__(self, broadcaster):
        self.broadcaster = broadcaster


def through_the_site(broadcaster):
    calls = []

    def invoke(function_name, payload):
        calls.append(function_name)
        return broadcast_with(SiteRuntime(broadcaster), payload)

    return RemoteBroadcaster(SITE_FUNCTION, invoke), calls


def test_a_submit_reaches_the_sites_broadcaster_through_its_function():
    site = BroadcasterAtTheSite()
    remote, calls = through_the_site(site)
    remote.submit(account_id="42", event_id="delivery:d1:a1", text="Words", url="https://news.example/s")
    assert site.submitted == [("42", "delivery:d1:a1", "Words", "https://news.example/s", None, False)]
    assert calls == ["papyrus-notifications-broadcast-machines-on-machines"]


def test_verified_cover_descriptor_survives_remote_broadcast_without_bytes():
    image = {"url": "https://news.example/cover.png", "sha256": "a" * 64, "contentType": "image/png", "size": 1234}
    site = BroadcasterAtTheSite()
    remote, _ = through_the_site(site)
    captured = []
    def invoke(function_name, payload):
        captured.append(payload)
        return broadcast_with(SiteRuntime(site), payload)
    remote = RemoteBroadcaster(SITE_FUNCTION, invoke)
    remote.submit(account_id="42", event_id="delivery:d1:a1", text="Words", url="https://news.example/s",
                  image=image, image_required=True)
    assert captured[0]["shareImageRequired"] is True
    assert "imageRequired" not in captured[0]
    assert site.submitted == [("42", "delivery:d1:a1", "Words", "https://news.example/s", image, True)]
    assert all(isinstance(value, (str, int, bool, type(None))) for value in site.submitted[0][4].values())


def test_a_refused_submit_is_the_same_refusal_on_the_runner():
    remote, _ = through_the_site(BroadcasterAtTheSite(refuse_submit=True))
    with pytest.raises(SubmitRefused):
        remote.submit(account_id="42", event_id="delivery:d1:a1", text="Words", url="https://news.example/s")


def test_a_delivery_comes_back_as_a_view_or_none():
    remote, _ = through_the_site(BroadcasterAtTheSite())
    assert remote.delivery("known") == DeliveryView(status="sent", post_id="1900", cost="0.20", attempts=1)
    assert remote.delivery("unknown") is None


def test_a_withdraw_returns_the_view_and_a_missing_one_is_a_record_error():
    remote, _ = through_the_site(BroadcasterAtTheSite())
    assert remote.withdraw("known", by="ryan").status == "withdrawn"
    with pytest.raises(RecordError) as refused:
        remote.withdraw("unknown", by="ryan")
    assert not isinstance(refused.value, SubmitRefused)


def test_a_site_not_wired_for_x_answers_that_nothing_can_be_posted():
    remote, _ = through_the_site(None)
    with pytest.raises(RecordError, match="not wired for X"):
        remote.delivery("known")


def test_only_a_sites_broadcast_function_is_invoked():
    with pytest.raises(ValueError):
        RemoteBroadcaster("papyrus-notifications-machines-on-machines", lambda name, payload: {})


def test_a_count_reaches_the_sites_broadcaster_and_comes_back():
    remote, calls = through_the_site(BroadcasterAtTheSite())
    assert remote.recent_count(account_id="42", query="#NewsroomAI") == 1200
    assert calls == [SITE_FUNCTION]


def test_a_refused_count_is_a_record_error_on_the_runner():
    remote, _ = through_the_site(BroadcasterAtTheSite())
    with pytest.raises(RecordError, match="paused"):
        remote.recent_count(account_id="42", query="#Refused")


def test_site_activity_counts_through_the_site_and_says_why_when_it_cannot():
    from papyrus_content.announcements import remote_broadcaster as module

    assert module.site_activity({}, lambda: {"accountId": "42"}) is None
    environment = {module.ENVIRONMENT: SITE_FUNCTION}
    remote, _ = through_the_site(BroadcasterAtTheSite())
    original = module.site_broadcaster
    module.site_broadcaster = lambda environ: remote
    try:
        assert module.site_activity(environment, lambda: {"accountId": "42"})("#NewsroomAI") == 1200
        with pytest.raises(RecordError, match="No X account"):
            module.site_activity(environment, lambda: {"accountId": None})("#NewsroomAI")
    finally:
        module.site_broadcaster = original


def test_thread_capability_and_ordered_media_and_resume_survive_remote_broadcast():
    class ThreadBroadcaster(BroadcasterAtTheSite):
        def supports_threads(self):
            return True

        def submit_thread(self, **kwargs):
            self.submitted.append(kwargs)

    site = ThreadBroadcaster()
    remote, calls = through_the_site(site)
    assert remote.supports_threads()
    posts = [{"text": "First", "media": {"url": "https://news.example/cover.png", "alt": "A diagram"}},
             {"text": "Last", "media": None}]
    remote.submit_thread(account_id="42", event_id="delivery:d1:a1", posts=posts,
                         url="https://news.example/story", after=("prior-post-id",))
    assert site.submitted == [{"account_id": "42", "event_id": "delivery:d1:a1", "posts": posts,
                               "url": "https://news.example/story", "after": ["prior-post-id"]}]
    assert calls == [SITE_FUNCTION, SITE_FUNCTION]


def test_old_site_broadcast_contract_reports_threads_unsupported():
    remote = RemoteBroadcaster(SITE_FUNCTION, lambda name, payload: {
        "ok": False, "error": "record", "message": "Unknown broadcast operation 'supports_threads'."})
    assert remote.supports_threads() is False
