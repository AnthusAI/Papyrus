"""The last check before an email goes: an issue that points to a landing page waits until the page is where the email says it is (PPY-0c1aac)."""
from __future__ import annotations

from papyrus_content.announcements.email_delivery import send_due_email
from papyrus_content.announcements.records import EMAIL, LANDING_PAGE


class Deliveries:
    def __init__(self, rows):
        self.rows, self.waits = rows, []

    def due(self, now):
        return list(self.rows)

    def wait_until(self, row, at, reason, *, by, now):
        self.waits.append((row["id"], at, reason))


class Email:
    takes = staticmethod(lambda row: True)


ROW = {"id": "d1", "channel": EMAIL, "accountId": "a", "dueAt": "2026-12-24T09:00:00Z"}


def test_an_issue_whose_page_is_not_where_the_email_says_waits_and_is_tried_again_in_five_minutes():
    deliveries = Deliveries([ROW])
    sent = send_due_email(deliveries, Email(), "2026-12-24T09:00:00Z", before_send=lambda row, now: False)
    assert sent == [] and deliveries.waits == [("d1", "2026-12-24T09:05:00Z", LANDING_PAGE)]


def test_an_issue_with_nothing_to_wait_for_goes_to_the_send_step():
    deliveries = Deliveries([ROW])
    asked = []
    try:
        send_due_email(deliveries, Email(), "2026-12-24T09:00:00Z", before_send=lambda row, now: asked.append(row["id"]) or True)
    except Exception:
        pass   # the stub has no worker behind it; reaching the send step is what is checked
    assert asked == ["d1"] and deliveries.waits == []
