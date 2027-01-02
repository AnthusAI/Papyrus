"""Which calls of a person's go through the announcements write door, and what the door serves (PPY-e7a232)."""
import pytest

from papyrus_content.announcements import edit_handlers, handlers, review_handlers
from papyrus_content.announcements.review_handlers import DOOR_WRITE_OPERATIONS, door_write_handlers, uses_write_door
from papyrus_content.images.handlers import Caller, Outcome


@pytest.fixture(autouse=True)
def signed_in(monkeypatch):
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)


def test_every_person_write_of_a_delivery_is_served_by_the_door_and_has_a_door_handler():
    written = {"announcements_withdraw", "announcements_release", "announcements_retry", "announcements_record_manual", "announcements_delivery_review_set", "announcements_draft",
               "announcements_candidate_choose", "announcements_pinned_change", "announcements_unlock", "announcements_correct"}
    assert written <= set(DOOR_WRITE_OPERATIONS)
    assert written <= set(door_write_handlers(object()))


def test_the_door_is_used_when_the_lane_opens_the_client_or_the_caller_says_so(monkeypatch):
    assert uses_write_door("announcements_withdraw", None, None)
    assert not uses_write_door("announcements_withdraw", lambda: object(), None)   # a spec's own fake client
    assert uses_write_door("announcements_withdraw", lambda: object(), True)       # the unified command's session client
    assert not uses_write_door("announcements_settings_show", None, None)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert not uses_write_door("announcements_withdraw", None, True)               # the AWS lane writes with its own role


@pytest.mark.parametrize("module", [review_handlers, edit_handlers, handlers])
def test_a_session_client_with_door_true_sends_each_door_operation_to_the_door(module, monkeypatch):
    sent = []
    monkeypatch.setattr(review_handlers, "through_write_door", lambda name, arguments, caller, client: sent.append(name) or Outcome({}, "pub"))
    made = module.signed_in_handlers(lambda: object(), door=True)
    for name in set(made) & set(DOOR_WRITE_OPERATIONS):
        made[name]({"delivery": "d-1"}, Caller(kind="person", subject="ellie"))
    assert set(sent) == set(made) & set(DOOR_WRITE_OPERATIONS) and sent


def test_a_person_session_uses_the_door_even_where_the_host_runs_in_the_aws_lane(monkeypatch):
    """The hosted tools run with PAPYRUS_GRAPHQL_AUTH=iam for their own reads, yet their client holds the person's token, which may not write a Delivery (PPY-fd1430)."""
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    assert uses_write_door("announcements_release", lambda: object(), review_handlers.PERSON_SESSION)
    assert uses_write_door("announcements_delivery_review_set", lambda: object(), review_handlers.PERSON_SESSION)
    assert not uses_write_door("announcements_settings_show", lambda: object(), review_handlers.PERSON_SESSION)


def test_a_bigger_budget_or_a_resume_puts_blocked_deliveries_back_through_the_door(monkeypatch):
    """`set-budget` saved the budget and then failed at this step, and `resume` failed outright: the release wrote Deliveries with the person's token (PPY-fd1430)."""
    from papyrus_content.announcements import x_runner

    assert "announcements_resume_deliveries" in DOOR_WRITE_OPERATIONS and "announcements_resume_deliveries" in door_write_handlers(object())

    class Rows:
        def for_account(self, channel, account):
            return [{"id": "d-1", "state": "blocked", "blockedReason": x_runner.BUDGET_REACHED_CODE}, {"id": "d-2", "state": "ready"}]

    class Control:
        def lift_budget_pause(self):
            return {"mode": "live", "accountId": "acct", "paused": False}

    given = []
    out = x_runner.resume_blocked(Rows(), Control(), by="ellie", now="2026-12-23T22:00:00Z", through=lambda ids, by, at: given.append((ids, by, at)) or ["done"])
    assert out == ["done"] and given == [(["d-1"], "ellie", "2026-12-23T22:00:00Z")]   # only the blocked one is named, and nothing is written here
