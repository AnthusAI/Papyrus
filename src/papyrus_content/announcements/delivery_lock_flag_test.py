from __future__ import annotations

from papyrus_content.announcements import delivery_lock
from papyrus_content.announcements.records import NONE
from papyrus_content.announcements.thread_posts_test import LATER, NOW, world  # noqa: F401
from papyrus_content.review_requests import get_review

PAST_THE_LOCK = "2026-12-14T14:05:00Z"


def test_the_flag_for_a_delivery_waiting_for_a_person_is_answered_when_the_delivery_is_locked(world):  # noqa: F811
    delivery = world.thread("hold", release=LATER)
    outcome = delivery_lock.lock_at_time(world.deliveries, delivery, now=PAST_THE_LOCK)
    assert outcome.action == delivery_lock.WAITING_FOR_PERSON and get_review(world.backend, outcome.flag)["state"] == "open"
    world.deliveries.change_approval(world.row(delivery), NONE, by="a person", now=PAST_THE_LOCK)
    locked = delivery_lock.lock_at_time(world.deliveries, delivery, now="2026-12-14T14:06:00Z")
    assert locked.row["lockedAt"]
    answered = get_review(world.backend, outcome.flag)
    assert answered["state"] == "answered" and answered["answer"]["decision"] == "acknowledge"


def test_a_second_wake_for_the_same_delivery_finds_the_same_flag_whatever_its_reason_says(world):  # noqa: F811
    delivery = world.thread("hold", release=LATER)
    first = delivery_lock.lock_at_time(world.deliveries, delivery, now=PAST_THE_LOCK)
    second = delivery_lock.lock_at_time(world.deliveries, delivery, now="2026-12-14T14:30:00Z")
    assert first.flag == second.flag == delivery_lock.not_locked_flag_id(world.row(delivery))


def test_a_flag_that_cannot_be_answered_does_not_stop_the_lock(world, monkeypatch):  # noqa: F811
    from papyrus_content import review_requests

    delivery = world.thread("hold", release=LATER)
    delivery_lock.lock_at_time(world.deliveries, delivery, now=PAST_THE_LOCK)
    world.deliveries.change_approval(world.row(delivery), NONE, by="a person", now=PAST_THE_LOCK)

    def refused(*_, **__):
        raise PermissionError("not authorized to updateReviewRequest")

    monkeypatch.setattr(review_requests, "answer_review", refused)
    assert delivery_lock.lock_at_time(world.deliveries, delivery, now="2026-12-14T14:06:00Z").row["lockedAt"]
