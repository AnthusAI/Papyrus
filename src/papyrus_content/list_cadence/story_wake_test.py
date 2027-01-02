"""The announce agent's worker, the parts that need no site (the behaviour is features_backend/announcements/announce-durable-triggers.feature)."""
import json

import pytest

from papyrus_content.agent_gate import run_context
from papyrus_content.agent_policy.resolve import PolicyState
from papyrus_content.announcements.link_reads import StoryRef
from papyrus_content.list_cadence import story_wake as worker
from papyrus_content.list_cadence.announce import Candidate
from papyrus_content.list_cadence.store import ListState


def request(change="stage_entered", stage="published", story="s", version="s-v3", what="stage_entered.published"):
    return {"input": {"story": story, "version": version, "change": change, "what": what, **({"stage": stage} if stage else {})}}


@pytest.mark.parametrize("given, trigger", [(request(), worker.PAGE_LIVE), (request("rated", None, what="rated.4.t"), worker.RATING_CHANGED)])
def test_a_wake_is_the_page_going_live_or_a_rating_change(given, trigger):
    assert worker.story_wake(given) == worker.StoryWake("s", "s-v3", given["input"]["change"], trigger)


@pytest.mark.parametrize("given", [request(stage="draft"), request("version_created", None), request("step_changed", None), request(story=""), request(version="")])
def test_any_other_wake_is_refused_and_nothing_is_made(given):
    with pytest.raises(worker.StoryWakeError):
        worker.story_wake(given)


def test_a_story_that_is_not_live_makes_nothing_and_says_so_with_a_reason_code():
    result = worker.not_live("s")
    assert result.outcome is None and result.declaration() == {"run_outcome": "nothing", "run_outcome_reason": worker.NOT_LIVE_CODE}


def environment(rung="observe", responsibility="announce"):
    return run_context.to_environment("run-1", responsibility, PolicyState(1, {"agents": {"announce": {"rung": rung}}}), None)


class Records:
    """What the tool writes through: the Announcements it would make are recorded, not written."""

    def __init__(self):
        self.made = []

    def announce(self, **arguments):
        self.made.append(arguments)


LISTS = {"everything": {"name": "All", "cadence": "each", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
                        "workingDocument": "delivery", "template": "roundup", "agent": "announce"}}
STORY = Candidate(StoryRef("s", "s-v3", 3), "science", "article", [], 4)


def services(candidate=STORY):
    return worker.Services(state=lambda: ListState(1, {"schemaVersion": 1, "lists": LISTS}), announcements=Records(), read_story=lambda lineage: candidate,
                           draft=lambda *_: pytest.fail("a run below draft writes no words"), account_id="acct")


def test_at_observe_the_tool_makes_nothing_and_says_which_rung_held_it_back():
    given = services()
    output = worker.announce_story("s", "s-v3", "rated", "rated.4.t", environ=environment("observe"), services=given)
    assert (output["run_outcome"], output["run_outcome_reason"], output["created"]) == ("nothing", "no_list_carries_story", False)
    assert given.announcements.made == []


def test_a_story_that_is_not_live_ends_the_run_as_nothing_with_its_reason():
    output = worker.announce_story("s", "s-v3", "stage_entered", "stage_entered.published", "published", environ=environment("prepare"), services=services(None))
    assert (output["run_outcome"], output["run_outcome_reason"]) == ("nothing", worker.NOT_LIVE_CODE)


def test_a_run_that_is_not_an_announce_wake_is_refused_because_the_tool_needs_the_policy_the_runner_read():
    with pytest.raises(worker.StoryWakeError):
        worker.announce_story("s", "s-v3", "rated", environ={}, services=services())
    with pytest.raises(worker.StoryWakeError):
        worker.announce_story("s", "s-v3", "rated", environ=environment(responsibility="rate"), services=services())


def test_real_services_need_the_sites_tenant_and_bucket_from_the_runner_and_never_guess():
    with pytest.raises(worker.StoryWakeError, match="PAPYRUS_TENANT_ID"):
        worker.default_services({})


def test_the_runner_names_the_site_store_in_the_childs_environment_only_when_the_request_does():
    from papyrus_content.procedure_runner import child_environment

    named = child_environment({"appsyncEndpoint": "https://x", "tenantId": "alpha", "siteBucket": "bucket"}, None)
    assert (named["PAPYRUS_TENANT_ID"], named["PAPYRUS_SITE_BUCKET"]) == ("alpha", "bucket")
    bare = child_environment({"appsyncEndpoint": "https://x"}, None)
    assert "PAPYRUS_TENANT_ID" not in bare and "PAPYRUS_SITE_BUCKET" not in bare


def test_a_story_with_no_published_copy_is_not_live():
    from procedures.newsroom.tests.fake_client import FakeAuthoringClient

    assert worker.read_candidate(FakeAuthoringClient(), "s") is None
    client = FakeAuthoringClient()
    client.upsert("PublishedItem", {"id": "published-s", "status": "unpublished", "versionNumber": 2, "metadata": json.dumps({})})
    assert worker.read_candidate(client, "s") is None


def test_the_deliver_step_for_x_runs_after_the_decision_and_its_refusal_stands():
    from papyrus_content.announcements.channel import ChannelNotAvailable

    sent = []
    given = services()
    given.send_x = lambda now: sent.append(now) or [{"id": "d1"}]
    output = worker.announce_story("s", "s-v3", "rated", "rated.4.t", environ=environment("observe"), services=given, now="2026-11-19T09:00:00Z")
    assert sent == ["2026-11-19T09:00:00Z"] and output["x_sent"] == ["d1"]

    def not_wired(now):
        raise ChannelNotAvailable("Announcements are turned on, but this site has no Caducus x channel wired")

    given.send_x = not_wired
    with pytest.raises(ChannelNotAvailable):
        worker.announce_story("s", "s-v3", "rated", "rated.4.t", environ=environment("observe"), services=given)


def test_the_issue_types_are_the_story_types_the_lists_write_their_issues_as():
    document = {"lists": {"weekly": {"issueType": "issue"}, "daily": {}, "each": {}}}
    assert worker.issue_types_of(document) == {"issue"}


def test_a_deliverys_approval_only_sends_what_is_due_and_reads_no_story():
    from papyrus_content.list_cadence import story_wake

    sent_rows = [{"id": "announcement-1#x#handle#g1"}]

    class SendOnly:
        send_x = staticmethod(lambda now: sent_rows)
        send_email = staticmethod(lambda now: [])
        send_linkedin = staticmethod(lambda now: [])

        def __getattr__(self, name):
            raise AssertionError(f"an approval reads nothing else: {name}")

    out = story_wake.send_only(SendOnly())
    assert out["x_sent"] == ["announcement-1#x#handle#g1"] and (out["run_outcome"], out["run_outcome_reason"]) == ("acted", "sent")
    sent_rows.clear()
    assert (story_wake.send_only(SendOnly())["run_outcome"], story_wake.send_only(SendOnly())["run_outcome_reason"]) == ("nothing", "nothing_due")


def test_a_wake_lists_what_it_wrote_for_undoing_the_run():
    from papyrus_content.announcements.decisions import Outcome
    from papyrus_content.list_cadence.announce import Result

    both = [{"id": "d1", "channel": "email"}, {"id": "d2", "channel": "x"}]
    made = Result(Outcome({"id": "a"}, both, True), "announced")
    assert [(write["kind"], write["id"]) for write in worker.writes_of(made, [], "s")] == [("delivery_created", "d1"), ("delivery_created", "d2")]
    added = Result(Outcome({"id": "a"}, both, False), "added", added=("x",))
    assert [write["id"] for write in worker.writes_of(added, [], "s")] == ["d2"], "only the channel this wake added: the other Delivery is an earlier run's"
    assert [(write["kind"], write["id"]) for write in worker.writes_of(made, [both[0]], "s")] == [("delivery_created", "d2"), ("delivery_sent", "d1")], "a Delivery that went is listed once, as sent"
    cancelled = Result(None, "cancelled", cancelled=("issue-1",))
    assert [(write["kind"], write["id"]) for write in worker.writes_of(cancelled, [], "s")] == [("not_reversible", "issue-1")]
    redrafted = Result(None, "redrafted", worked=True)
    assert [(write["kind"], write["id"]) for write in worker.writes_of(redrafted, [], "s")] == [("not_reversible", "s")]
    assert worker.writes_of(Result(None, "nothing", code="no_list"), [], "s") == []
    assert worker.writes_of(None, [{"id": "d9", "channel": "x"}]) == [{"kind": "delivery_sent", "id": "d9", "operation": "announce", "channel": "x"}]


def test_a_wake_checks_every_announcement_of_the_story_before_it_sends_and_lists_what_it_finished():
    from papyrus_content.agent_run_writes import invariant_writes
    from papyrus_content.announcements.invariants import FINISHED_CORRECTION, Finding, Report

    class Client:
        def list_by_index(self, index, partition, **_):
            assert (index, partition) == ("semanticRelationsByObjectState", "item#s#current")
            return [{"subjectId": "announcement-1"}, {"subjectId": "announcement-2"}]

    checked = []

    def check(announcement):
        checked.append(announcement)
        return Report(announcement, [Finding(FINISHED_CORRECTION, ("d1", "d2"), True)] if announcement == "announcement-1" else [])

    given = services()
    given.announcements.client, given.invariants = Client(), check
    reports = worker.checked_announcements(given, "s", "announcement-3")
    assert checked == ["announcement-1", "announcement-2", "announcement-3"]
    assert [(write["kind"], write["id"]) for write in invariant_writes(reports)] == [("not_reversible", "d1 and d2")]
    given.invariants = None
    assert worker.checked_announcements(given, "s", None) == []
