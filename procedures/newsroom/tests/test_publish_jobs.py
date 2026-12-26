"""Builds of a publish as jobs (PPY-3acc8d): answered at once, joined by a retry of the same story, queued when the site is busy and built
by whoever holds the lease, and asked about later. The lock table is moto's DynamoDB; the projection itself is replaced by a recorder."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import time
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import boto3
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_client import FakeAuthoringClient  # noqa: E402

from papyrus_content.localize import auto  # noqa: E402
from papyrus_content.projection.lease import ProjectionLeaseHeld  # noqa: E402
from papyrus_content.projection.model import ProjectionReport  # noqa: E402
from papyrus_content.projection.publish_jobs import DONE, QUEUED, RUNNING, STALE_SECONDS, PublishJobs  # noqa: E402
from papyrus_content.publishing import ItemFields, publish_item, save_item  # noqa: E402

HANDLER_PATH = Path(__file__).resolve().parents[3] / "amplify/functions/content-actions/handler.py"
specification = importlib.util.spec_from_file_location("content_actions_handler_jobs", HANDLER_PATH)
handler = importlib.util.module_from_spec(specification)
specification.loader.exec_module(handler)

TABLE = "papyrus-projection-locks"
BUCKET = "site-bucket"
ENVIRONMENT = {
    "AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test",
    "PAPYRUS_PUBLICATION_KIND": "s3-projection", "PAPYRUS_SITE_BUCKET": BUCKET, "PAPYRUS_PROJECTION_LOCK_TABLE": TABLE,
}


REAL_SCHEDULE_PROJECTION_TASK = handler.schedule_projection_task


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


class LockTableCase(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = mock.patch.dict("os.environ", ENVIRONMENT)
        self.environment.start()
        self.moto = mock_aws()
        self.moto.start()
        self.table = boto3.resource("dynamodb").create_table(
            TableName=TABLE, KeySchema=[{"AttributeName": "publication", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "publication", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST",
        )
        self.clock = Clock()
        self.ids = iter(f"job-{number}" for number in range(1, 100))
        self.jobs = PublishJobs(self.table, BUCKET, clock=self.clock, new_id=lambda: next(self.ids))

    def tearDown(self) -> None:
        self.moto.stop()
        self.environment.stop()


class PublishJobsTest(LockTableCase):
    def test_a_request_queues_a_job_and_a_second_request_joins_it(self) -> None:
        job, joined = self.jobs.request("story-1", 3)
        self.assertFalse(joined)
        self.assertEqual((job["jobId"], job["state"]), ("job-1", QUEUED))
        again, joined = self.jobs.request("story-1", 4)
        self.assertTrue(joined)   # still queued: that build reads the data when it starts, so it builds version 4
        self.assertEqual(again["jobId"], "job-1")
        self.assertEqual(self.jobs.queued_items(), {"story-1"})

    def test_a_running_build_is_joined_for_its_own_version_and_a_new_version_gets_a_new_job(self) -> None:
        self.jobs.request("story-1", 3)
        self.jobs.take("story-1")
        self.jobs.start("story-1", "job-1")
        same, joined = self.jobs.request("story-1", 3)
        self.assertTrue(joined)
        self.assertEqual(same["state"], RUNNING)
        newer, joined = self.jobs.request("story-1", 4)
        self.assertFalse(joined)
        self.assertEqual(newer["jobId"], "job-2")
        self.jobs.finish("story-1", "job-1", ok=True, outcome={"paths": ["a"]})   # the older build ends: the newer job is not overwritten
        self.assertEqual(self.jobs.status("story-1")["jobId"], "job-2")
        self.assertEqual(self.jobs.status("story-1")["state"], QUEUED)

    def test_a_job_nobody_touched_for_longer_than_a_function_may_run_is_not_joined(self) -> None:
        self.jobs.request("story-1", 3)
        self.clock.now += STALE_SECONDS + 1
        self.assertTrue(self.jobs.status("story-1")["stale"])
        fresh, joined = self.jobs.request("story-1", 3)
        self.assertFalse(joined)
        self.assertEqual(fresh["jobId"], "job-2")

    def test_a_finished_job_reports_its_outcome(self) -> None:
        self.jobs.request("story-1", 3, announce={"publishedItemId": "published-story-1"})
        self.jobs.start("story-1", "job-1")
        self.jobs.finish("story-1", "job-1", ok=True, outcome={"paths": ["posts/story-1/index.html"], "url": "https://example.org/posts/story-1/"})
        status = self.jobs.status("story-1")
        self.assertEqual(status["state"], DONE)
        self.assertEqual(status["outcome"]["url"], "https://example.org/posts/story-1/")
        self.assertEqual(self.jobs.announcement("story-1"), {"publishedItemId": "published-story-1"})


class ItemPagesPassJobTest(LockTableCase):
    """The item-pages follow-up is one pass over every item page, done in parts (PPY-664fac)."""

    def running_pass(self) -> str:
        job, _joined = self.jobs.request_pass("__item-pages__")
        self.jobs.take("__item-pages__")
        return self.jobs.start("__item-pages__", job["jobId"])

    def test_a_pass_that_has_not_started_is_joined_like_any_queued_job(self) -> None:
        first, joined = self.jobs.request_pass("__item-pages__")
        self.assertFalse(joined)
        again, joined = self.jobs.request_pass("__item-pages__")
        self.assertTrue(joined)
        self.assertEqual(again["jobId"], first["jobId"])
        self.assertNotIn("rerun", self.jobs.status("__item-pages__"))

    def test_a_part_out_of_time_goes_back_in_the_queue_with_where_it_stopped(self) -> None:
        job_id = self.running_pass()
        self.assertEqual(self.jobs.queued_items(), set())
        self.assertTrue(self.jobs.pause("__item-pages__", job_id, "item-40"))
        status = self.jobs.status("__item-pages__")
        self.assertEqual((status["state"], status["resumeAfter"], status["jobId"]), (QUEUED, "item-40", job_id))
        self.assertEqual(self.jobs.queued_items(), {"__item-pages__"})

    def test_a_request_while_the_pass_runs_or_waits_part_way_marks_it_to_run_again_instead_of_restarting_it(self) -> None:
        job_id = self.running_pass()
        joined_running, joined = self.jobs.request_pass("__item-pages__")
        self.assertTrue(joined)
        self.assertEqual(joined_running["jobId"], job_id)
        self.jobs.pause("__item-pages__", job_id, "item-40")
        self.assertTrue(self.jobs.request_pass("__item-pages__")[1])
        status = self.jobs.status("__item-pages__")
        self.assertEqual((status["jobId"], status["resumeAfter"], status["rerun"]), (job_id, "item-40", True))   # the part already done is kept

    def test_a_pass_that_ends_while_marked_is_not_done_but_runs_once_more_from_the_start(self) -> None:
        job_id = self.running_pass()
        self.jobs.request_pass("__item-pages__")
        self.assertFalse(self.jobs.finish("__item-pages__", job_id, ok=True, outcome={"written": 3}, unless_rerun=True))
        self.assertTrue(self.jobs.pause("__item-pages__", job_id, None))
        status = self.jobs.status("__item-pages__")
        self.assertEqual(status["state"], QUEUED)
        self.assertNotIn("rerun", status)
        self.assertNotIn("resumeAfter", status)
        self.assertEqual(self.jobs.queued_items(), {"__item-pages__"})

    def test_a_pass_that_ends_unmarked_is_done_and_forgets_where_it_was(self) -> None:
        job_id = self.running_pass()
        self.jobs.pause("__item-pages__", job_id, "item-40")
        self.jobs.take("__item-pages__")
        self.jobs.start("__item-pages__", job_id)
        self.assertTrue(self.jobs.finish("__item-pages__", job_id, ok=True, outcome={"written": 3}, unless_rerun=True))
        status = self.jobs.status("__item-pages__")
        self.assertEqual(status["state"], DONE)
        self.assertNotIn("resumeAfter", status)

    def test_a_stale_pass_left_by_a_stopped_function_is_replaced_not_joined(self) -> None:
        old = self.running_pass()
        self.clock.now += STALE_SECONDS + 1
        fresh, joined = self.jobs.request_pass("__item-pages__")
        self.assertFalse(joined)
        self.assertNotEqual(fresh["jobId"], old)
        self.assertFalse(self.jobs.pause("__item-pages__", old, "item-9"))   # the stopped part can no longer write over the new job


def published_story(client, item_id: str = "story-1", *, publish: bool = True) -> None:
    fields = ItemFields(type="page", slug=item_id, section=None, front_matter_yaml="title: A story\n", body_markus="Some text.\n", aliases=[], id=item_id)
    save_item(client, fields, actor="editor", now="2026-11-08T00:00:00Z")
    if publish:
        publish_item(client, item_id, actor="editor", now="2026-11-08T00:00:00Z")


class FakeLease:
    """The projection lease, held by nobody or by someone else."""

    def __init__(self, held_by_other: bool = False) -> None:
        self.held_by_other = held_by_other
        self.wait_seconds = 120.0
        self.depth = 0
        self.holds = 0   # how many times the lease was taken, nested holds not counted

    @contextmanager
    def held(self):
        if self.held_by_other:
            raise ProjectionLeaseHeld(BUCKET, TABLE, {"owner": "deploy", "purpose": "deploy render", "expiresAt": 1}, self.wait_seconds)
        self.holds += 1 if self.depth == 0 else 0
        self.depth += 1
        try:
            yield self
        finally:
            self.depth -= 1

    def interactive_waiting(self) -> bool:
        return False   # nobody is waiting for it in these cases (test_drain_fair_turn.py covers that)

    def yield_to_interactive(self) -> bool:
        return False


def fake_context(client, lease: FakeLease):
    from papyrus_content.projection.source import PublishedContentSource

    context = SimpleNamespace(source=PublishedContentSource(client), projector=SimpleNamespace(item_page_paths=lambda summary: [f"{summary.slug}/index.html"]), lease=lease, invalidate=None)

    @contextmanager
    def leased():
        with lease.held():
            yield

    context.leased = leased
    return context


class AsynchronousPublishTest(LockTableCase):
    def setUp(self) -> None:
        super().setUp()
        self.client = FakeAuthoringClient()
        published_story(self.client)
        self.lease = FakeLease()
        self.scheduled: list[dict] = []
        self.projected: list[str] = []
        self.patches = [
            mock.patch.object(handler, "create_authoring_client", return_value=(self.client, {})),
            mock.patch.object(handler, "render_preflight"),
            mock.patch.object(handler, "projection_context", side_effect=lambda client: fake_context(client, self.lease)),
            mock.patch.object(handler, "schedule_projection_task", side_effect=lambda task, reason: self.scheduled.append(task) or True),
            mock.patch.object(handler, "project", side_effect=self.project),
            mock.patch("papyrus_content.localize.auto.request_translations", return_value={"requested": [], "reason": "a test"}),
        ]
        for patcher in self.patches:
            patcher.start()

    def tearDown(self) -> None:
        for patcher in reversed(self.patches):
            patcher.stop()
        super().tearDown()

    def project(self, context, item_id, unpublished=False):
        self.projected.append(item_id)
        report = ProjectionReport()
        report.written = [f"{item_id}/index.html"]
        report.item_paths = [f"{item_id}/index.html"]
        return report

    def publish(self, item_id: str = "story-1") -> dict:
        return handler.handler({"fieldName": "publishItem", "arguments": {"input": json.dumps({"id": item_id, "async": True})}, "identity": {"username": "editor", "claims": {}}})

    def unpublish(self, item_id: str = "story-1", **arguments) -> dict:
        return handler.handler({"fieldName": "unpublishItem", "arguments": {"input": json.dumps({"id": item_id, **arguments})}, "identity": {"username": "editor", "claims": {}}})

    def status(self, item_id: str = "story-1") -> dict:
        return handler.handler({"fieldName": "publishItem", "arguments": {"input": json.dumps({"id": item_id, "jobStatus": True})}, "identity": {"username": "editor", "claims": {}}})

    def test_the_publish_answers_with_a_job_and_builds_nothing_itself(self) -> None:
        answer = self.publish()
        self.assertTrue(answer["ok"])
        self.assertTrue(answer["scheduled"])
        self.assertEqual(answer["projection"]["state"], QUEUED)
        self.assertFalse(answer["projection"]["joined"])
        self.assertEqual(answer["itemPaths"], ["story-1/index.html"])
        self.assertEqual(self.projected, [])
        self.assertEqual([task["task"] for task in self.scheduled], ["item"])
        self.assertEqual(self.scheduled[0]["jobId"], answer["projection"]["jobId"])

    def test_an_async_unpublish_answers_with_a_job_and_the_job_takes_the_page_down(self) -> None:
        answer = self.unpublish(**{"async": True})
        self.assertTrue(answer["ok"] and answer["changed"])
        self.assertEqual(answer["projection"]["state"], QUEUED)
        self.assertEqual(self.projected, [])   # AppSync's 30 seconds never wait for the page work (PPY-f171b4)
        self.assertEqual([(task["task"], task["unpublished"]) for task in self.scheduled], [("item", True)])
        self.assertEqual(self.client.get_record("PublishedItem", "published-story-1"), None)
        self.assertEqual(self.status()["projection"]["state"], QUEUED)
        self.assertTrue(handler.handler({"projectionTask": self.scheduled[0]}, None)["ok"])
        status = self.status()["projection"]
        self.assertEqual((status["state"], status["jobId"]), (DONE, answer["projection"]["jobId"]))
        self.assertEqual(status["paths"], ["story-1/index.html"])

    def test_an_unpublish_without_async_still_builds_while_the_call_waits(self) -> None:
        answer = self.unpublish()
        self.assertTrue(answer["projected"])
        self.assertEqual(self.projected, ["story-1"])
        self.assertEqual(self.scheduled, [])

    def test_publishing_the_same_story_again_joins_the_build_instead_of_starting_another(self) -> None:
        first = self.publish()
        second = self.publish()
        self.assertTrue(second["projection"]["joined"])
        self.assertEqual(second["projection"]["jobId"], first["projection"]["jobId"])
        self.assertEqual(len(self.scheduled), 1)

    def queue(self, item_id: str) -> dict:
        return handler.handler({"fieldName": "publishItem", "arguments": {"input": json.dumps({"id": item_id, "async": True, "queueOnly": True})}, "identity": {"username": "editor", "claims": {}}})

    def drain(self) -> dict:
        return handler.handler({"fieldName": "publishItem", "arguments": {"input": json.dumps({"drain": True})}, "identity": {"username": "editor", "claims": {}}})

    def test_a_batch_queues_every_story_starts_no_build_and_one_drain_builds_them_all_under_one_lease(self) -> None:
        published_story(self.client, "story-2")
        first, second = self.queue("story-1"), self.queue("story-2")
        self.assertTrue(first["projection"]["queued"] and second["projection"]["queued"])
        self.assertEqual(self.scheduled, [])   # no projection task per Story: nothing takes the lease yet
        self.assertTrue(self.drain()["scheduled"])
        self.assertEqual([task["task"] for task in self.scheduled], ["drain"])   # one task for the whole batch
        handler.handler({"projectionTask": self.scheduled[0]}, None)
        self.assertEqual(sorted(self.projected), ["story-1", "story-2"])
        self.assertEqual(self.lease.holds, 1)   # one hold of the lease built both
        self.assertEqual(self.jobs_status("story-1")["state"], DONE)
        self.assertEqual(self.jobs_status("story-2")["state"], DONE)

    def test_the_status_follows_the_build_to_its_end(self) -> None:
        published_story(self.client, "story-3", publish=False)   # a first publish: the publish asks for its translations, the build does not
        answer = self.publish("story-3")
        self.assertEqual(self.status("story-3")["projection"]["state"], QUEUED)
        result = handler.handler({"projectionTask": self.scheduled[0]}, None)
        self.assertTrue(result["ok"])
        status = self.status("story-3")["projection"]
        self.assertEqual(status["state"], DONE)
        self.assertEqual(status["jobId"], answer["projection"]["jobId"])
        self.assertEqual(status["itemPaths"], ["story-3/index.html"])
        self.assertEqual(auto.request_translations.call_count, 1)   # asked once, by the publish, not again by the build

    def test_a_build_that_finds_the_site_busy_leaves_the_story_queued_and_is_not_a_failure(self) -> None:
        self.publish()
        self.lease.held_by_other = True
        self.assertEqual(handler.handler({"projectionTask": self.scheduled[0]}, None), {"ok": True, "queued": True})
        self.assertEqual(self.lease.wait_seconds, handler.QUEUED_LEASE_WAIT_SECONDS)   # a few seconds, not two minutes
        self.assertEqual(self.projected, [])
        self.assertEqual(self.jobs_status()["state"], QUEUED)

    def test_a_site_busy_for_longer_than_every_retry_never_dead_letters_the_story_and_it_is_built_once_free(self) -> None:
        self.publish()
        self.lease.held_by_other = True
        for _attempt in range(5):
            self.assertEqual(handler.handler({"projectionTask": self.scheduled[0]}, None), {"ok": True, "queued": True})   # no failure, however often it meets the busy site
        self.assertEqual(self.jobs.queued_items(), {"story-1"})
        self.lease.held_by_other = False
        handler.handler({"projectionTask": {"task": "drain"}}, None)   # what the holder asks for on letting go
        self.assertEqual((self.projected, self.jobs_status()["state"], self.jobs.queued_items()), (["story-1"], DONE, set()))

    def test_a_build_the_holder_is_already_making_or_a_newer_request_replaced_is_not_a_failure(self) -> None:
        jobs = handler.publish_jobs_from_environment()   # with the clock the function reads, so a build that runs is not taken for an abandoned one
        self.publish()
        task = {"projectionTask": self.scheduled[0]}
        job_id = self.scheduled[0]["jobId"]
        self.lease.held_by_other = True
        jobs.take("story-1")
        jobs.start("story-1", job_id)   # the holder's drain is building it now
        self.assertEqual(handler.handler(task, None), {"ok": True, "queued": False, "coveredBy": job_id})
        self.assertEqual(jobs.queued_items(), set())   # and it is not built a second time
        jobs.finish("story-1", job_id, ok=False, outcome={"error": "x"})
        newer, _joined = jobs.request("story-1", None)
        self.assertNotEqual(newer["jobId"], job_id)
        self.assertEqual(handler.handler(task, None), {"ok": True, "queued": True, "coveredBy": newer["jobId"]})
        self.assertEqual(jobs.queued_items(), {"story-1"})

    def test_a_change_made_while_its_story_is_being_built_is_built_after_that_and_is_not_a_failure(self) -> None:
        jobs = handler.publish_jobs_from_environment()
        jobs.start("story-1", None)
        self.lease.held_by_other = True
        task = {"projectionTask": {"task": "item", "itemId": "story-1"}}   # no job id: it cannot tell whether the running build saw its change
        self.assertEqual(handler.handler(task, None), {"ok": True, "queued": True})
        self.assertEqual(jobs.queued_items(), {"story-1"})

    def test_a_build_nobody_asked_for_by_job_gets_a_record_while_it_waits(self) -> None:
        self.lease.held_by_other = True
        task = {"projectionTask": {"task": "item", "itemId": "story-1"}}   # a draft preview's build: no job id
        self.assertEqual(handler.handler(task, None), {"ok": True, "queued": True})
        self.assertEqual(self.jobs_status()["state"], QUEUED)   # the freshness alarm reads this record

    def test_the_lease_holder_builds_what_was_queued_and_the_queued_build_retry_then_does_nothing(self) -> None:
        published_story(self.client, "story-2")
        self.publish("story-1")
        self.publish("story-2")
        story_1_task, story_2_task = self.scheduled[0], self.scheduled[1]
        self.lease.held_by_other = True
        self.assertEqual(handler.handler({"projectionTask": story_2_task}, None), {"ok": True, "queued": True})   # busy: story-2 stays queued
        self.lease.held_by_other = False
        handler.handler({"projectionTask": story_1_task}, None)       # builds story-1, then story-2 from the queue, before letting go
        self.assertEqual(self.projected, ["story-1", "story-2"])
        self.assertEqual(self.jobs_status("story-2")["state"], DONE)
        retried = handler.handler({"projectionTask": story_2_task}, None)   # Lambda's retry of the busy build
        self.assertTrue(retried["alreadyBuilt"])
        self.assertEqual(self.projected, ["story-1", "story-2"])

    def test_one_queued_item_pages_run_covers_every_publish_before_it(self) -> None:
        handler.schedule_item_pages("story-1")
        handler.schedule_item_pages("story-2")
        self.assertEqual([task["task"] for task in self.scheduled], ["item-pages"])

    # ------------------------------------------------------------------ the item-pages pass in parts (PPY-664fac)

    def fake_item_pages(self, stop_at: str = "story-5"):
        """``project_item_pages`` replaced: it records where each part started and stops at ``stop_at`` when it is out of time."""
        self.item_page_parts: list[str | None] = []

        def run(context, *, except_item_id=None, after=None, out_of_time=None, finish=True):
            self.item_page_parts.append(after)
            self.projected.append("__item-pages__")
            report = ProjectionReport()
            report.resume_after = stop_at if (out_of_time is not None and out_of_time()) else None
            return report

        patcher = mock.patch.object(handler, "project_item_pages", side_effect=run)
        patcher.start()
        self.addCleanup(patcher.stop)

    def invocation(self, seconds_left: float):
        return SimpleNamespace(get_remaining_time_in_millis=lambda: seconds_left * 1000)

    def test_the_drain_builds_queued_stories_before_the_item_pages_pass(self) -> None:
        self.fake_item_pages()
        published_story(self.client, "story-2")
        handler.schedule_item_pages(None)   # queued first ...
        self.queue("story-2")               # ... and a story after it
        handler.handler({"projectionTask": {"task": "drain"}}, None)
        self.assertEqual(self.projected, ["story-2", "__item-pages__"])

    def test_the_item_pages_task_builds_queued_stories_before_its_part(self) -> None:
        self.fake_item_pages()
        published_story(self.client, "story-2")
        handler.schedule_item_pages(None)
        task = self.scheduled[0]
        self.queue("story-2")
        handler.handler({"projectionTask": task}, None)
        self.assertEqual(self.projected, ["story-2", "__item-pages__"])

    def test_a_failed_item_pages_part_in_a_drain_is_retried_as_the_pass(self) -> None:
        handler.schedule_item_pages(None)
        before = len(self.scheduled)
        with mock.patch.object(handler, "project_item_pages", side_effect=RuntimeError("timeout")):
            handler.handler({"projectionTask": {"task": "drain"}}, None)
        retries = self.scheduled[before:]
        self.assertIn({"task": "item-pages"}, retries)
        self.assertFalse([task for task in retries if task.get("itemId") == "__item-pages__"])

    def test_an_item_pages_part_out_of_time_lets_go_and_the_next_part_goes_on_where_it_stopped(self) -> None:
        self.fake_item_pages(stop_at="story-5")
        handler.schedule_item_pages(None)
        task = self.scheduled[0]
        result = handler.handler({"projectionTask": task}, self.invocation(handler.DRAIN_RESERVE_SECONDS))   # no time left past the reserve
        self.assertTrue(result["ok"])
        self.assertEqual(self.lease.depth, 0, "the lease is let go normally, not left to expire")
        status = self.jobs_status("__item-pages__")
        self.assertEqual((status["state"], status["resumeAfter"]), (QUEUED, "story-5"))
        self.assertEqual(self.scheduled[-1], {"task": "drain"})   # handed on to a fresh invocation
        handler.handler({"projectionTask": self.scheduled[-1]}, self.invocation(900))
        self.assertEqual(self.item_page_parts, [None, "story-5"])
        self.assertEqual(self.jobs_status("__item-pages__")["state"], DONE)

    def test_a_change_during_the_pass_makes_it_run_once_more_from_the_start(self) -> None:
        self.fake_item_pages(stop_at="story-5")
        handler.schedule_item_pages(None)
        handler.handler({"projectionTask": self.scheduled[0]}, self.invocation(handler.DRAIN_RESERVE_SECONDS))
        handler.schedule_item_pages("story-1")   # a publish while the pass waits part way: no second task, the pass is marked
        self.assertEqual([task["task"] for task in self.scheduled], ["item-pages", "drain"])
        handler.handler({"projectionTask": {"task": "drain"}}, self.invocation(900))   # finishes the pass, then queues it again from the start
        self.assertEqual(self.jobs_status("__item-pages__")["state"], QUEUED)
        self.assertNotIn("resumeAfter", self.jobs_status("__item-pages__"))
        handler.handler({"projectionTask": {"task": "drain"}}, self.invocation(900))
        self.assertEqual(self.item_page_parts, [None, "story-5", None])
        self.assertEqual(self.jobs_status("__item-pages__")["state"], DONE)

    def test_the_drain_starts_no_story_it_has_no_time_to_finish(self) -> None:
        clock = SimpleNamespace(now=0.0)
        fake_time = SimpleNamespace(monotonic=lambda: clock.now, time=lambda: 1_000_000.0 + clock.now)

        def slow_project(context, item_id, unpublished=False):
            clock.now += 300   # a story build takes five minutes on this site
            return self.project(context, item_id, unpublished)

        for item_id in ("story-2", "story-3"):
            published_story(self.client, item_id)
        self.publish("story-1")
        self.queue("story-2")
        self.queue("story-3")
        with mock.patch.object(handler, "time", fake_time), mock.patch.object(handler, "project", side_effect=slow_project):
            handler.handler({"projectionTask": self.scheduled[0]}, self.invocation(900))
        self.assertEqual(self.projected, ["story-1", "story-2"])   # at 600 s, 255 s were left of 855: too few for another 300 s build
        self.assertEqual(self.jobs_status("story-3")["state"], QUEUED)
        self.assertEqual(self.scheduled[-1], {"task": "drain"})

    def test_a_story_queued_while_the_pass_runs_stops_the_part_and_is_built_before_the_pass_goes_on(self) -> None:
        clock = SimpleNamespace(now=0.0)
        fake_time = SimpleNamespace(monotonic=lambda: clock.now, time=time.time, sleep=time.sleep)
        parts: list[str | None] = []

        def pass_with_a_story_arriving(context, *, except_item_id=None, after=None, out_of_time=None, finish=True):
            parts.append(after)
            self.projected.append("__item-pages__")
            report = ProjectionReport()
            if after is None:
                self.queue("story-2")
                clock.now += handler.PASS_GUARANTEED_SECONDS + 1
                report.resume_after = "story-5" if out_of_time() else None
            return report

        published_story(self.client, "story-2")
        handler.schedule_item_pages(None)
        with mock.patch.object(handler, "time", fake_time), mock.patch.object(handler, "project_item_pages", side_effect=pass_with_a_story_arriving):
            handler.handler({"projectionTask": self.scheduled[0]}, self.invocation(900))
            handler.handler({"projectionTask": {"task": "drain"}}, self.invocation(900))
        self.assertEqual(self.projected, ["__item-pages__", "story-2", "__item-pages__"])
        self.assertEqual(parts, [None, "story-5"])
        self.assertEqual(self.jobs_status("__item-pages__")["state"], DONE)

    def test_a_deferred_task_waiting_in_the_queue_does_not_stop_a_part_of_the_pass(self) -> None:
        clock = SimpleNamespace(now=0.0)
        fake_time = SimpleNamespace(monotonic=lambda: clock.now, time=time.time, sleep=time.sleep)
        parts_that_stopped: list[bool] = []

        def pass_with_a_deferred_task_waiting(context, *, except_item_id=None, after=None, out_of_time=None, finish=True):
            handler.publish_jobs_from_environment().defer_task({"task": "home-page-snapshot"})
            clock.now += handler.PASS_GUARANTEED_SECONDS + 1
            parts_that_stopped.append(out_of_time())
            return ProjectionReport()

        handler.schedule_item_pages(None)
        with mock.patch.object(handler, "time", fake_time), mock.patch.object(handler, "project_item_pages", side_effect=pass_with_a_deferred_task_waiting):
            handler.handler({"projectionTask": self.scheduled[0]}, self.invocation(900))
        self.assertEqual(parts_that_stopped, [False])
        self.assertEqual(self.jobs_status("__item-pages__")["state"], DONE)

    def test_the_last_part_of_the_pass_logs_one_line_saying_the_pass_finished(self) -> None:
        handler.schedule_item_pages(None)
        with mock.patch.object(handler, "project_item_pages", side_effect=lambda *_arguments, **_keywords: ProjectionReport()), mock.patch("builtins.print") as printed:
            handler.handler({"projectionTask": self.scheduled[0]}, self.invocation(900))
        lines = [json.loads(call.args[0]) for call in printed.call_args_list if call.args and str(call.args[0]).startswith("{")]
        finished = [line for line in lines if line.get("event") == "papyrus_item_pages_finished"]
        self.assertEqual(len(finished), 1)
        self.assertIsNotNone(finished[0]["requestedAt"])

    def test_a_pass_on_a_site_that_publishes_steadily_still_finishes_because_each_part_gets_its_guaranteed_time_and_saves_its_progress(self) -> None:
        clock = SimpleNamespace(now=0.0)
        fake_time = SimpleNamespace(monotonic=lambda: clock.now, time=time.time, sleep=time.sleep)
        items = [f"page-{number}" for number in range(8)]
        seconds_per_page = 50.0
        rendered_in_each_part: list[list[str]] = []
        arrivals = iter(f"story-{number}" for number in range(2, 40))

        def real_shaped_pass(context, *, except_item_id=None, after=None, out_of_time=None, finish=True):
            report = ProjectionReport()
            rendered: list[str] = []
            published_story(self.client, (arrival := next(arrivals)))
            self.queue(arrival)
            for item_id in (entry for entry in items if after is None or entry > after):
                if rendered and out_of_time():
                    break
                clock.now += seconds_per_page
                rendered.append(item_id)
                report.resume_after = item_id
            rendered_in_each_part.append(rendered)
            if rendered and rendered[-1] == items[-1]:
                report.resume_after = None
            return report

        handler.schedule_item_pages(None)
        with mock.patch.object(handler, "time", fake_time), mock.patch.object(handler, "project_item_pages", side_effect=real_shaped_pass):
            handler.handler({"projectionTask": self.scheduled[0]}, self.invocation(900))
            for _drain in range(6):
                if self.jobs_status("__item-pages__")["state"] == DONE:
                    break
                handler.handler({"projectionTask": {"task": "drain"}}, self.invocation(900))
        self.assertEqual(self.jobs_status("__item-pages__")["state"], DONE)
        every_part_but_the_last = rendered_in_each_part[:-1]
        self.assertTrue(every_part_but_the_last)
        for rendered in every_part_but_the_last:
            self.assertGreaterEqual(len(rendered) * seconds_per_page, handler.PASS_GUARANTEED_SECONDS)
        self.assertEqual(sorted({page for part in rendered_in_each_part for page in part}), items)

    def test_queued_stories_are_built_oldest_request_first_not_in_id_order(self) -> None:
        for item_id in ("story-2", "story-3"):
            published_story(self.client, item_id)
        self.queue("story-3")
        time.sleep(0.01)
        self.queue("story-2")
        handler.handler({"projectionTask": {"task": "drain"}}, self.invocation(900))
        self.assertEqual(self.projected, ["story-3", "story-2"])

    def busy_site(self) -> ProjectionLeaseHeld:
        return ProjectionLeaseHeld("lease", "table", {"owner": "another projection", "expiresAt": 60, "purpose": "x"}, 2.0)

    def test_a_task_that_is_not_a_build_and_finds_the_site_busy_is_kept_not_failed_however_often(self) -> None:
        task = {"task": "page-refresh-rerender", "scope": "all", "jobKey": "k", "jobId": "j"}
        with mock.patch.object(handler, "_run_projection_task", side_effect=self.busy_site()):
            answers = [handler.run_projection_task(task, None) for _attempt in range(4)]
        self.assertTrue(all(answer["deferred"] and answer["ok"] for answer in answers))
        self.assertEqual(len({answer["key"] for answer in answers}), 1)   # the same task kept once
        self.assertEqual(len(self.jobs.queued_items()), 1)

    def test_a_deferred_task_is_asked_for_again_when_the_holder_lets_go_and_is_not_built_as_a_story(self) -> None:
        task = {"task": "home-page-snapshot"}
        with mock.patch.object(handler, "_run_projection_task", side_effect=self.busy_site()):
            handler.run_projection_task(task, None)
        handler.handler({"projectionTask": {"task": "drain"}}, None)
        self.assertEqual(self.projected, [])
        self.assertIn(task, [{key: value for key, value in asked.items() if key != "tenantId"} for asked in self.scheduled])
        self.assertEqual(self.jobs.queued_items(), set())

    def test_a_deferred_task_whose_holder_died_is_asked_for_again_by_the_freshness_sweep(self) -> None:
        task = {"task": "home-page-snapshot"}
        with mock.patch.object(handler, "_run_projection_task", side_effect=self.busy_site()):
            handler.run_projection_task(task, None)
        asked_before = len(self.scheduled)
        handler.run_freshness_check()
        self.assertEqual(len(self.scheduled), asked_before)   # newly deferred: the sweep leaves it to the holder
        real_check = handler.freshness_check
        with mock.patch.object(handler, "freshness_check", side_effect=lambda jobs: real_check(jobs, clock=lambda: time.time() + 11 * 60)):
            result = handler.run_freshness_check()
        self.assertGreaterEqual(result["oldestMinutes"], 10)
        self.assertIn(task, [{key: value for key, value in asked.items() if key != "tenantId"} for asked in self.scheduled[asked_before:]])

    def test_a_pass_paused_between_parts_is_asked_for_again_by_the_sweep_after_two_minutes_not_ten(self) -> None:
        job, _joined = self.jobs.request("__item-pages__", None)
        self.jobs.start("__item-pages__", job["jobId"])
        self.jobs.pause("__item-pages__", job["jobId"], "story-5")
        asked_before = len(self.scheduled)
        real_check = handler.freshness_check
        paused_at = self.jobs.clock()
        with mock.patch.object(handler, "freshness_check", side_effect=lambda jobs: real_check(jobs, clock=lambda: paused_at + 30)):
            handler.run_freshness_check()
        self.assertEqual(len(self.scheduled), asked_before)
        with mock.patch.object(handler, "freshness_check", side_effect=lambda jobs: real_check(jobs, clock=lambda: paused_at + 3 * 60)):
            result = handler.run_freshness_check()
        self.assertLess(result["oldestMinutes"], 10)
        self.assertEqual(self.scheduled[asked_before:], [{"task": "drain"}])

    def _drain_the_scheduled_freshness_check_asks_for(self, environment: dict, tenant_acted_for: str | None, unset: tuple = ()) -> list[dict]:
        job, _joined = self.jobs.request("__item-pages__", None)
        self.jobs.start("__item-pages__", job["jobId"])
        self.jobs.pause("__item-pages__", job["jobId"], "story-5")
        paused_at = self.jobs.clock()
        invoked: list[dict] = []
        lambda_client = SimpleNamespace(invoke=lambda **arguments: invoked.append(json.loads(arguments["Payload"])))
        real_check = handler.freshness_check
        with mock.patch.object(handler, "schedule_projection_task", REAL_SCHEDULE_PROJECTION_TASK), \
                mock.patch.dict("os.environ", {"AWS_LAMBDA_FUNCTION_NAME": "content-actions", **environment}), \
                mock.patch.object(handler, "current_tenant_context", return_value=SimpleNamespace(tenant_id=tenant_acted_for)), \
                mock.patch("papyrus_content.tenancy.is_shared_stack", return_value=False), mock.patch("papyrus_content.tenant_context.is_shared_stack", return_value=False), \
                mock.patch("boto3.client", return_value=lambda_client), \
                mock.patch.object(handler, "freshness_check", side_effect=lambda jobs: real_check(jobs, clock=lambda: paused_at + 3 * 60)):
            for name in unset:
                os.environ.pop(name, None)
            handler.handler({"projectionTask": {"task": "freshness-check"}}, None)
        return invoked

    def test_the_scheduled_freshness_check_on_a_dedicated_stack_asks_for_the_drain_it_finds_waiting_as_the_stacks_fixed_tenant(self) -> None:
        invoked = self._drain_the_scheduled_freshness_check_asks_for({"PAPYRUS_TENANT_ID": "dedicated-tenant"}, "dedicated-tenant")
        self.assertEqual(invoked, [{"projectionTask": {"task": "drain", "tenantId": "dedicated-tenant"}}])

    def test_the_scheduled_freshness_check_on_a_stack_with_no_tenant_asks_for_the_drain_with_none_named(self) -> None:
        invoked = self._drain_the_scheduled_freshness_check_asks_for({}, None, unset=("PAPYRUS_TENANT_ID",))
        self.assertEqual(invoked, [{"projectionTask": {"task": "drain"}}])

    def test_on_a_shared_stack_the_freshness_check_schedules_nothing_and_says_so_loudly(self) -> None:
        job, _joined = self.jobs.request("__item-pages__", None)
        self.jobs.start("__item-pages__", job["jobId"])
        self.jobs.pause("__item-pages__", job["jobId"], "story-5")
        paused_at = self.jobs.clock()
        real_check = handler.freshness_check
        printed: list[str] = []
        asked_before = len(self.scheduled)
        with mock.patch("papyrus_content.tenancy.is_shared_stack", return_value=True), \
                mock.patch("builtins.print", side_effect=lambda *args, **kwargs: printed.append(" ".join(map(str, args)))), \
                mock.patch.object(handler, "freshness_check", side_effect=lambda jobs: real_check(jobs, clock=lambda: paused_at + 3 * 60)):
            handler.handler({"projectionTask": {"task": "freshness-check"}}, None)
        self.assertEqual(len(self.scheduled), asked_before)
        self.assertTrue([line for line in printed if "papyrus_freshness_sweep_cannot_schedule_on_shared_stack" in line])

    def test_a_deferred_task_recorded_but_missing_from_the_queue_is_put_back_by_the_sweep_and_asked_for_again(self) -> None:
        task = {"task": "page-refresh-rerender", "scope": "story", "jobKey": "rerender#story#a#purge#", "jobId": "job-1"}
        key = self.jobs.defer_task(task)
        self.jobs.take(key)
        self.assertEqual(self.jobs.queued_items(), set())
        asked_before = len(self.scheduled)
        handler.run_freshness_check()
        self.assertIn({"task": "page-refresh-rerender", "scope": "story", "jobKey": "rerender#story#a#purge#", "jobId": "job-1"}, [{k: v for k, v in asked.items() if k != "tenantId"} for asked in self.scheduled[asked_before:]])

    def test_a_sweep_that_cannot_look_for_lost_deferred_tasks_still_measures_and_says_so(self) -> None:
        with mock.patch.object(type(self.jobs), "requeue_orphaned_deferred_tasks", side_effect=PermissionError("AccessDeniedException: not authorized to perform dynamodb:Scan")), \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            answer = handler.run_freshness_check()
        self.assertTrue(answer["ok"])
        self.assertIn("papyrus_deferred_task_requeue_failed", printed.getvalue())
        self.assertIn("AccessDeniedException", printed.getvalue())

    def test_deferring_the_same_task_again_puts_its_record_back_in_the_queue(self) -> None:
        task = {"task": "home-page-snapshot"}
        key = self.jobs.defer_task(task)
        self.jobs.take(key)
        self.assertEqual(self.jobs.defer_task(task), key)
        self.assertEqual(self.jobs.queued_items(), {key})

    def test_page_refreshes_of_one_request_deferred_several_times_are_asked_for_once(self) -> None:
        older = {"task": "page-refresh-rerender", "jobKey": "rerender#story#a#purge#", "jobId": "job-1"}
        newer = {"task": "page-refresh-rerender", "jobKey": "rerender#story#a#purge#", "jobId": "job-2"}
        other = {"task": "page-refresh-rerender", "jobKey": "rerender#story#b#purge#", "jobId": "job-3"}
        self.assertEqual(handler.without_repeated_refreshes([older, newer, other]), [newer, other])

    def test_a_build_task_that_still_raises_names_its_task_in_the_failure(self) -> None:
        with mock.patch.object(handler, "_run_projection_task", side_effect=self.busy_site()):
            with self.assertRaises(handler.ProjectionTaskFailed) as raised:
                handler.run_projection_task({"task": "item", "itemId": "story-1"}, None)
        self.assertIn("item:", str(raised.exception))

    def test_a_drain_that_came_while_another_task_held_the_lease_is_answered_when_that_task_finishes(self) -> None:
        self.publish()
        self.lease.held_by_other = True
        handler.handler({"projectionTask": self.scheduled[0]}, None)   # the build met the busy site and was turned away
        self.lease.held_by_other = False
        with mock.patch.object(handler, "_run_projection_task", return_value={"ok": True}):
            handler.run_projection_task({"task": "home-page-snapshot"}, None)
        self.assertEqual(self.scheduled[-1], {"task": "drain"})

    def test_work_nobody_turned_away_has_its_own_task_coming_so_no_drain_is_asked_for_too(self) -> None:
        self.publish()
        asked_before = len(self.scheduled)
        with mock.patch.object(handler, "_run_projection_task", return_value={"ok": True}):
            handler.run_projection_task({"task": "home-page-snapshot"}, None)
        self.assertEqual(len(self.scheduled), asked_before)

    def test_a_pass_stopped_part_way_always_leaves_a_drain_coming(self) -> None:
        self.fake_item_pages(stop_at="story-5")
        handler.schedule_item_pages(None)
        handler.handler({"projectionTask": self.scheduled[0]}, self.invocation(handler.DRAIN_RESERVE_SECONDS))
        self.assertEqual(self.jobs_status("__item-pages__")["state"], QUEUED)
        self.assertEqual(self.scheduled[-1], {"task": "drain"})

    def test_handing_on_never_loops_an_empty_queue_asks_for_nothing_and_a_drain_that_finds_nothing_asks_for_nothing(self) -> None:
        asked_before = len(self.scheduled)
        with mock.patch.object(handler, "_run_projection_task", return_value={"ok": True}):
            handler.run_projection_task({"task": "home-page-snapshot"}, None)
        handler.after_release(self.jobs)
        handler.handler({"projectionTask": {"task": "drain"}}, None)
        self.assertEqual(len(self.scheduled), asked_before)

    def test_a_drain_that_builds_what_was_queued_asks_for_nothing_after(self) -> None:
        self.publish()
        asked_before = len(self.scheduled)
        handler.handler({"projectionTask": self.scheduled[0]}, None)
        handler.handler({"projectionTask": {"task": "drain"}}, None)
        self.assertEqual(len(self.scheduled), asked_before)

    def test_each_story_build_logs_when_it_was_asked_for_and_when_its_pages_were_written(self) -> None:
        self.publish()
        printed: list[str] = []
        with mock.patch("builtins.print", side_effect=lambda *args, **kwargs: printed.append(" ".join(map(str, args)))):
            handler.handler({"projectionTask": self.scheduled[0]}, None)
        built = [json.loads(line) for line in printed if "papyrus_story_pages_built" in line]
        self.assertEqual(len(built), 1)
        self.assertEqual(built[0]["itemId"], "story-1")
        self.assertGreaterEqual(built[0]["writtenAt"], built[0]["requestedAt"])
        self.assertIn("waitSeconds", built[0])

    def test_a_rebuild_of_a_story_whose_last_build_is_done_logs_no_wait_from_the_old_request(self) -> None:
        self.publish()
        handler.handler({"projectionTask": self.scheduled[0]}, None)
        printed: list[str] = []
        with mock.patch("builtins.print", side_effect=lambda *args, **kwargs: printed.append(" ".join(map(str, args)))):
            handler.handler({"projectionTask": {"task": "item", "itemId": "story-1"}}, None)
        self.assertEqual([line for line in printed if "papyrus_story_pages_built" in line], [])

    def test_every_invocation_is_one_metered_run_named_after_what_it_does(self) -> None:
        self.assertEqual(handler.metered_caller({"fieldName": "publishItem"}), ("lambda:content-actions:publishItem", False))
        self.assertEqual(handler.metered_caller({"projectionTask": {"task": "item"}}), ("lambda:content-actions:item", False))
        self.assertEqual(handler.metered_caller({"projectionTask": {"task": "deploy-render"}}), ("lambda:content-actions:deploy-render", True))

    def jobs_status(self, item_id: str = "story-1") -> dict:
        return PublishJobs(self.table, BUCKET).status(item_id)


class RealFreshnessSweepTest(LockTableCase):
    """The scheduled freshness check with nothing mocked about who it acts for: the handler itself must put the stack's tenant in force before it schedules anything."""

    def test_a_dedicated_stack_sweep_with_no_caller_acts_for_its_fixed_tenant_and_the_drain_it_asks_for_names_it(self) -> None:
        job, _joined = self.jobs.request("__item-pages__", None)
        self.jobs.start("__item-pages__", job["jobId"])
        self.jobs.pause("__item-pages__", job["jobId"], "story-5")
        paused_at = self.jobs.clock()
        invoked: list[dict] = []
        lambda_client = SimpleNamespace(invoke=lambda **arguments: invoked.append(json.loads(arguments["Payload"])))
        real_check = handler.freshness_check
        with mock.patch.object(handler, "schedule_projection_task", REAL_SCHEDULE_PROJECTION_TASK), \
                mock.patch.dict("os.environ", {"AWS_LAMBDA_FUNCTION_NAME": "content-actions", "PAPYRUS_TENANT_ID": "dedicated-tenant"}), \
                mock.patch("papyrus_content.tenancy.is_shared_stack", return_value=False), mock.patch("papyrus_content.tenant_context.is_shared_stack", return_value=False), \
                mock.patch("boto3.client", return_value=lambda_client), \
                mock.patch.object(handler, "freshness_check", side_effect=lambda jobs: real_check(jobs, clock=lambda: paused_at + 3 * 60)):
            handler.handler({"projectionTask": {"task": "freshness-check"}}, None)
        self.assertEqual(invoked, [{"projectionTask": {"task": "drain", "tenantId": "dedicated-tenant"}}])


if __name__ == "__main__":
    unittest.main()


class ScriptedClient:
    """Answers ``publishItem`` from a script: the first answer is the publish, the rest are the status questions."""

    def __init__(self, answers: list[dict]) -> None:
        self.answers = list(answers)
        self.inputs: list[dict] = []

    def graphql(self, query: str, variables: dict) -> dict:
        self.inputs.append(json.loads(variables["input"]))
        answer = json.dumps(self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])
        return {"publishItem": answer, "unpublishItem": answer}


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class CliWaitsForTheJobTest(unittest.TestCase):
    """The signed-in CLI asks for a background build and then asks about it, in short calls, so AppSync's 30 seconds never cut it off."""

    def trigger(self, answers: list[dict], timeout: str = "60", *, unpublished: bool = False):
        from papyrus_content.projection_trigger import item_task, trigger_projection_as_user

        client, clock = ScriptedClient(answers), FakeTime()
        with mock.patch.dict("os.environ", {"PAPYRUS_PROJECTION_TIMEOUT_SECONDS": timeout}):
            outcome = trigger_projection_as_user(client, item_task("story-1", unpublished=unpublished), sleep=clock.sleep, clock=clock.clock)
        return outcome, client

    def test_a_build_that_ends_is_reported_as_projected_with_its_pages(self) -> None:
        outcome, client = self.trigger([
            {"ok": True, "scheduled": True, "itemPaths": ["story-1/index.html"], "url": "https://example.org/story-1/", "projection": {"jobId": "job-1", "state": "queued", "joined": False}},
            {"ok": True, "projection": {"jobId": "job-1", "state": "running"}},
            {"ok": True, "projection": {"jobId": "job-1", "state": "done", "paths": ["story-1/index.html", "index.html"], "itemPaths": ["story-1/index.html"], "invalidation": {"status": "ok", "paths": ["/story-1/"]}}},
        ])
        self.assertEqual(client.inputs[0], {"id": "story-1", "async": True})
        self.assertEqual(client.inputs[1], {"id": "story-1", "jobStatus": True})
        self.assertTrue(outcome["ok"])
        self.assertEqual(outcome["status"], "projected")
        self.assertEqual(outcome["paths"], ["story-1/index.html", "index.html"])
        self.assertEqual(outcome["url"], "https://example.org/story-1/")

    def test_an_unpublish_is_asked_for_in_the_background_and_followed_by_its_job(self) -> None:
        outcome, client = self.trigger([
            {"ok": True, "changed": True, "scheduled": True, "itemPaths": [], "projection": {"jobId": "job-1", "state": "queued", "joined": False}},
            {"ok": True, "projection": {"jobId": "job-1", "state": "running"}},
            {"ok": True, "projection": {"jobId": "job-1", "state": "done", "paths": ["story-1/index.html", "_papyrus/retired.json"]}},
        ], unpublished=True)
        self.assertEqual(client.inputs[0], {"id": "story-1", "async": True})
        self.assertEqual(client.inputs[1], {"id": "story-1", "jobStatus": True})
        self.assertTrue(outcome["ok"])
        self.assertEqual(outcome["paths"], ["story-1/index.html", "_papyrus/retired.json"])

    def test_an_unpublish_still_going_when_the_wait_ends_is_still_running_not_failed(self) -> None:
        outcome, _client = self.trigger([{"ok": True, "projection": {"jobId": "job-1", "state": "running"}}], timeout="10", unpublished=True)
        self.assertIsNone(outcome["ok"])
        self.assertEqual(outcome["status"], "still-running")
        self.assertIn("papyrus stories unpublish --id story-1", outcome["retry"])

    def test_a_build_still_going_when_the_wait_ends_is_still_running_not_failed(self) -> None:
        from papyrus_content.publish_stages import projected_stage

        outcome, _client = self.trigger([
            {"ok": True, "scheduled": True, "itemPaths": ["story-1/index.html"], "projection": {"jobId": "job-1", "state": "queued", "joined": True}},
            {"ok": True, "projection": {"jobId": "job-1", "state": "queued"}},
        ], timeout="10")
        self.assertIsNone(outcome["ok"])
        self.assertEqual(outcome["status"], "still-running")
        self.assertTrue(outcome["joined"])
        self.assertIn("job-1", outcome["error"])
        self.assertEqual(projected_stage(outcome)["status"], "still-running")

    def test_a_failed_build_is_failed_with_its_reason(self) -> None:
        outcome, _client = self.trigger([
            {"ok": True, "projection": {"jobId": "job-1", "state": "queued"}},
            {"ok": True, "projection": {"jobId": "job-1", "state": "failed", "error": "the page cannot be rendered"}},
        ])
        self.assertFalse(outcome["ok"])
        self.assertEqual(outcome["error"], "the page cannot be rendered")

    def test_a_backend_that_predates_background_builds_is_refused_with_what_to_deploy(self) -> None:
        for unpublished in (False, True):
            outcome, client = self.trigger([{"ok": True, "projected": True, "paths": ["story-1/index.html"], "itemPaths": ["story-1/index.html"]}], unpublished=unpublished)
            self.assertEqual(len(client.inputs), 1)   # no waiting inside the call, no second try
            self.assertFalse(outcome["ok"])
            self.assertEqual(outcome["status"], "failed")
            self.assertIn("Deploy a backend that includes PPY-f171b4", outcome["error"])
