from datetime import timedelta

from papyrus_content.announcements.email_delivery import send_due_email
from papyrus_content.announcements.records import EMAIL, LANDING_PAGE, QUIET_HOURS, READY
from papyrus_content.list_cadence import late_issue
from procedures.newsroom.tests.fake_client import FakeAuthoringClient

LISTS = {"weekly": {"template": "roundup"}, "alerts": {"template": "single"}}
RELEASE = "2026-12-28T09:00:00Z"


class Deliveries:
    def __init__(self, client, rows):
        self.client, self.rows, self.blocked, self.waits = client, rows, [], []

    def due(self, now):
        return list(self.rows)

    def block(self, row, reason, *, by, now):
        self.blocked.append((row["id"], reason))
        return row

    def wait_until(self, row, at, reason, *, by, now):
        self.waits.append((row["id"], reason))


class Email:
    takes = staticmethod(lambda row: True)


def row_of(**changes):
    return {"id": "d1", "announcementId": "a1", "channel": EMAIL, "accountId": "a", "state": READY, "audience": ["weekly"], "releaseAt": RELEASE, "dueAt": RELEASE, **changes}


def at(delay):
    return (late_issue.moment_of(RELEASE) + delay).isoformat().replace("+00:00", "Z")


def run(row, delay, **options):
    deliveries = Deliveries(FakeAuthoringClient(), [row])
    guard = late_issue.guard(deliveries, lists=lambda: LISTS)
    reached = []
    try:
        send_due_email(deliveries, Email(), at(delay), too_late=guard, before_send=lambda each, now: reached.append(each["id"]) or False, **options)
    except Exception:
        pass
    return deliveries, reached


def test_an_issue_on_time_goes_on_to_the_send_step():
    deliveries, reached = run(row_of(), timedelta(minutes=5))
    assert reached == ["d1"] and deliveries.blocked == []


def test_an_issue_just_inside_the_limit_still_goes():
    deliveries, reached = run(row_of(), late_issue.MAXIMUM_LATENESS)
    assert reached == ["d1"] and deliveries.blocked == []


def test_an_issue_past_the_limit_is_blocked_and_never_reaches_the_send_step():
    deliveries, reached = run(row_of(), late_issue.MAXIMUM_LATENESS + timedelta(minutes=1))
    assert reached == [] and deliveries.blocked == [("d1", late_issue.BLOCKED_REASON)]


def test_an_email_of_a_list_that_is_not_a_roundup_is_never_held_back_for_lateness():
    deliveries, reached = run(row_of(audience=["alerts"]), timedelta(days=2))
    assert reached == ["d1"] and deliveries.blocked == []


def test_a_wait_the_machine_chose_counts_from_its_end():
    chosen_wait_end = at(timedelta(days=1))
    deliveries, reached = run(row_of(nextAttemptAt=chosen_wait_end, waitingFor="post spacing"), timedelta(days=1, minutes=30))
    assert reached == ["d1"] and deliveries.blocked == []


def test_a_wait_for_the_landing_page_does_not_hide_lateness():
    deliveries, reached = run(row_of(nextAttemptAt=at(timedelta(hours=5)), waitingFor=LANDING_PAGE), timedelta(hours=5))
    assert reached == [] and len(deliveries.blocked) == 1


def test_a_row_that_is_not_waiting_to_go_is_left_alone():
    deliveries, reached = run(row_of(state="blocked"), timedelta(days=2))
    assert deliveries.blocked == []


def test_blocking_raises_one_flag_that_names_what_a_person_can_do():
    from papyrus_content.review_requests import get_review

    row = row_of(id="announcement-1#email#handle#g1")
    deliveries, _ = run(row, timedelta(days=1))
    flag = get_review(deliveries.client, late_issue.late_flag_id(row))
    assert flag["subject"] == {"type": "announcement", "id": "a1"}
    assert flag["state"] == "open" and "announcements schedule" in flag["ask"] and "announcements resume" not in flag["ask"]


def test_an_issue_late_again_at_its_new_time_asks_again():
    assert late_issue.late_flag_id(row_of()) != late_issue.late_flag_id(row_of(releaseAt="2026-12-29T09:00:00Z"))
