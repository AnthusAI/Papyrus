import pytest

from papyrus_content import agent_wakes
from papyrus_content.announcements import withdraw_wake
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.fakes import FakeX, StoryRecordsBackend
from papyrus_content.announcements.records import DELIVERY_WITHDRAWN, SENT, json_list
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles
from papyrus_content.announcements.review_handlers import withdraw
from papyrus_content.announcements.x_channel import XChannel
from papyrus_content.images.handlers import Caller, ImageOperationError

NOW = "2026-12-28T04:00:00Z"
POST_WORDS = "A look at secrets.\n\nhttps://machines.example/s?utm_source=x"
ENVIRONMENT = {"PAPYRUS_AGENT_PUBLICATION_ID": "mom", "PAPYRUS_GRAPHQL_ENDPOINT": "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql",
               "PAPYRUS_TENANT_ID": "alpha"}
EDITOR = Caller(kind="person", subject="ellie", is_admin=False)


class SentPostOnX:
    def __init__(self):
        self.backend = StoryRecordsBackend()
        self.deliveries = Deliveries(self.backend, MemoryDeliveryFiles(self.backend))
        self.x = FakeX()
        row = self.deliveries.create("announcement-1", Plan(channel="x", account_id="mom", approval="none", approval_policy="test", text=POST_WORDS), release_at=NOW, by="announce", now=NOW)
        self.backend.records["Delivery"][row["id"]]["attempts"] = [{"number": 1, "outcome": "sent", "eventId": "event-1"}]
        self.row = self.deliveries.finish(self.deliveries.get(row["id"]), SENT, by="worker", note="sent", now=NOW)
        XChannel(self.x).submit({"id": row["id"], "channel": "x", "accountId": "mom"}, POST_WORDS, "event-1")
        self.x.deliver("event-1")

    def current(self):
        return self.deliveries.get(self.row["id"])


@pytest.fixture
def sent_post(monkeypatch):
    world = SentPostOnX()
    world.sent_wakes = []
    monkeypatch.setattr(agent_wakes, "wake_sender", lambda sqs=None: world.sent_wakes.append)
    return world


def test_withdrawing_a_post_that_went_records_the_request_and_hands_it_to_the_runner(sent_post):
    answer = withdraw(sent_post.backend, {"delivery": sent_post.row["id"]}, EDITOR, None, MemoryDeliveryFiles(sent_post.backend), environ=ENVIRONMENT)
    assert answer.result["state"] == "withdrawal_requested" and answer.result["withdrawnBy"] == "ellie"
    assert len(sent_post.sent_wakes) == 1
    request = sent_post.sent_wakes[0]
    assert request["withdrawPost"] == {"deliveryId": sent_post.row["id"], "by": "ellie"} and request["publicationId"] == "mom" and request["tenantId"] == "alpha"
    assert withdraw_wake.status_of(sent_post.current()) == withdraw_wake.PENDING
    assert sent_post.current()["state"] == SENT


def test_asking_again_while_the_request_waits_sends_nothing_more(sent_post):
    arguments = {"delivery": sent_post.row["id"]}
    files = MemoryDeliveryFiles(sent_post.backend)
    withdraw(sent_post.backend, arguments, EDITOR, None, files, environ=ENVIRONMENT)
    again = withdraw(sent_post.backend, arguments, EDITOR, None, files, environ=ENVIRONMENT)
    assert len(sent_post.sent_wakes) == 1 and again.result["state"] == "withdrawal_requested" and "still waiting" in again.result["note"]


def test_a_lane_without_the_runner_wiring_still_says_service_unavailable(sent_post):
    with pytest.raises(ImageOperationError) as refused:
        withdraw(sent_post.backend, {"delivery": sent_post.row["id"]}, EDITOR, None, MemoryDeliveryFiles(sent_post.backend), environ={})
    assert refused.value.code == "service_unavailable" and not sent_post.sent_wakes


def test_the_runner_deletes_the_post_and_withdraws_the_delivery_as_the_one_who_asked(sent_post):
    outcome = withdraw_wake.perform(sent_post.backend, sent_post.row["id"], "ellie", sent_post.x, now=NOW)
    assert outcome["result"] == "withdrawn" and sent_post.x.withdrawals == ["event-1"]
    row = sent_post.current()
    assert row["state"] == DELIVERY_WITHDRAWN and "withdrawn by ellie" in json_list(row["history"])[-1]["note"]


def test_a_refusal_by_x_is_written_on_the_delivery_and_flagged_not_left_as_requested(sent_post):
    class Refusing:
        def delivery(self, event_id):
            return None

    outcome = withdraw_wake.perform(sent_post.backend, sent_post.row["id"], "ellie", Refusing(), now=NOW)
    assert outcome["result"] == "failed"
    row = sent_post.current()
    assert row["state"] == SENT and withdraw_wake.status_of(row) == withdraw_wake.FAILED
    assert "not up at X" in withdraw_wake.reason_of_last_failure(row)
    assert len(sent_post.backend.rows("ReviewRequest")) == 1


def test_a_failed_request_may_be_asked_for_again(sent_post):
    class Refusing:
        def delivery(self, event_id):
            return None

    withdraw_wake.perform(sent_post.backend, sent_post.row["id"], "ellie", Refusing(), now=NOW)
    answer = withdraw(sent_post.backend, {"delivery": sent_post.row["id"]}, EDITOR, None, MemoryDeliveryFiles(sent_post.backend), environ=ENVIRONMENT)
    assert len(sent_post.sent_wakes) == 1 and "The last request failed" in answer.result["note"]


def test_a_withdrawal_wake_is_one_wake_for_one_request(sent_post):
    first = withdraw_wake.wake_request(sent_post.current(), "ellie", ENVIRONMENT)
    assert first["wakeKey"] == withdraw_wake.wake_request(sent_post.current(), "bea", ENVIRONMENT)["wakeKey"]


def test_a_withdrawal_by_an_agent_in_a_persons_session_says_an_agent_did_it(sent_post):
    agent_in_ellies_session = Caller(kind="agent", subject="ellie", is_admin=False)
    answer = withdraw(sent_post.backend, {"delivery": sent_post.row["id"]}, agent_in_ellies_session, None, MemoryDeliveryFiles(sent_post.backend), environ=ENVIRONMENT)
    assert answer.result["withdrawnBy"] == "ellie via an agent"
    assert sent_post.sent_wakes[0]["withdrawPost"]["by"] == "ellie via an agent"
