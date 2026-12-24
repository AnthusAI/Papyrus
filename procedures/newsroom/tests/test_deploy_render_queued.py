"""A deploy render that finds the site's lease held is queued, never reported done: a drain (or the task scheduled for it) renders it as soon as the lease is free."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest import mock

import test_publish_jobs as base
from papyrus_content.projection.lease import ProjectionLeaseHeld
from papyrus_content.projection.publish_jobs import DONE, QUEUED

handler = base.handler


def a_report():
    render = SimpleNamespace(unpurged=[], errors=[], written=["index.html"])
    return SimpleNamespace(ok=True, render=render, drift=SimpleNamespace(errors=[]), to_dict=lambda: {"ok": True, "rendered": 1})


class DeployRenderQueuedTest(base.AsynchronousPublishTest):
    def setUp(self) -> None:
        super().setUp()
        self.shell_runs = 0
        self.held = ProjectionLeaseHeld(base.BUCKET, base.TABLE, {"owner": "lambda-1", "purpose": "lambda projection", "expiresAt": 1795320000}, 120)
        self.fake_item_pages()
        plain = handler.projection_context.side_effect if hasattr(handler.projection_context, "side_effect") else None

        def with_writer(client):
            context = plain(client)
            context.writer = None
            return context

        patcher = mock.patch.object(handler, "projection_context", side_effect=with_writer)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("ensure_item_languages", "ensure_item_decks", "ensure_localize_flags_closed", "ensure_rules_are_a_list", "ensure_retired_settings_removed", "ensure_retired_list_fields_removed"):
            patcher = mock.patch.object(handler, name, return_value={})
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ("ensure_publication_from_environment", "ensure_default_editorial_policies"):
            patcher = mock.patch.object(handler, name)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(handler, "drift_metric_line", return_value="")
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(handler, "current_tenant_context", return_value=SimpleNamespace(tenant_id="t"))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(handler, "deploy_render_shell", side_effect=self.shell)
        patcher.start()
        self.addCleanup(patcher.stop)

    def shell(self, context):
        if self.lease.held_by_other:
            raise self.held
        self.shell_runs += 1
        return a_report()

    def deploy(self) -> dict:
        printed: list[str] = []
        with mock.patch("builtins.print", side_effect=lambda *args, **kwargs: printed.append(" ".join(map(str, args)))):
            answer = handler.run_deploy_render_task(self.client)
        self.printed = printed
        return answer

    def test_a_held_lease_queues_the_render_and_says_so_never_a_silent_ok(self) -> None:
        self.lease.held_by_other = True
        answer = self.deploy()
        self.assertIn("queued", answer)
        self.assertNotIn("skipped", answer)
        self.assertEqual(self.shell_runs, 0)
        self.assertEqual(self.jobs.status(handler.DEPLOY_RENDER_JOB)["state"], QUEUED)
        self.assertEqual(self.jobs.queued_items(), {handler.DEPLOY_RENDER_JOB})
        self.assertEqual([task["task"] for task in self.scheduled], ["deploy-render-shell"])
        line = next(json.loads(text) for text in self.printed if "DeployRenderDrift" in text)
        self.assertIn("queued", line["deployRender"])
        self.assertNotIn("skipped", line["deployRender"])

    def test_the_queued_render_runs_when_the_lease_is_free_and_queues_the_item_pages(self) -> None:
        self.lease.held_by_other = True
        self.deploy()
        self.lease.held_by_other = False
        handler.handler({"projectionTask": self.scheduled[0]}, None)
        self.assertEqual(self.shell_runs, 1)
        self.assertEqual(self.jobs.status(handler.DEPLOY_RENDER_JOB)["state"], DONE)
        self.assertEqual(self.projected, ["__item-pages__"])   # the same drain went on to the item pages
        self.assertEqual(self.jobs.queued_items(), set())

    def test_a_drain_renders_the_deploy_before_stories_and_the_item_pages(self) -> None:
        base.published_story(self.client, "story-2")
        handler.schedule_item_pages(None)
        self.queue("story-2")
        self.lease.held_by_other = True
        self.deploy()
        self.lease.held_by_other = False
        handler.handler({"projectionTask": {"task": "drain"}}, None)
        self.assertEqual(self.shell_runs, 1)
        self.assertEqual(self.projected, ["story-2", "__item-pages__"])
        self.assertEqual(handler.drain_order(handler.DEPLOY_RENDER_JOB) < handler.drain_order("story-2") < handler.drain_order(handler.ITEM_PAGES_JOB), True)

    def test_a_drain_running_older_code_leaves_the_deploys_render_queued_and_the_new_code_runs_it(self) -> None:
        self.lease.held_by_other = True
        with mock.patch.dict(handler.os.environ, {"PAPYRUS_RENDER_VERSION": "fp-new"}):
            self.deploy()
        self.lease.held_by_other = False
        with mock.patch.dict(handler.os.environ, {"PAPYRUS_RENDER_VERSION": "fp-old"}):
            handler.handler({"projectionTask": {"task": "drain"}}, None)
        self.assertEqual(self.shell_runs, 0)
        self.assertEqual(self.jobs.status(handler.DEPLOY_RENDER_JOB)["state"], QUEUED)
        self.assertIn(handler.DEPLOY_RENDER_JOB, self.jobs.queued_items())
        with mock.patch.dict(handler.os.environ, {"PAPYRUS_RENDER_VERSION": "fp-new"}):
            handler.handler({"projectionTask": {"task": "drain"}}, None)
        self.assertEqual(self.shell_runs, 1)
        self.assertEqual(self.jobs.status(handler.DEPLOY_RENDER_JOB)["state"], DONE)

    def test_a_second_deploy_replaces_the_code_version_the_queued_render_needs(self) -> None:
        self.lease.held_by_other = True
        for version in ("fp-1", "fp-2"):
            with mock.patch.dict(handler.os.environ, {"PAPYRUS_RENDER_VERSION": version}):
                self.deploy()
        self.assertEqual(self.jobs.status(handler.DEPLOY_RENDER_JOB)["requiresCode"], "fp-2")
        self.assertEqual([task["task"] for task in self.scheduled], ["deploy-render-shell", "drain"])

    def test_a_second_deploy_joins_the_queued_render(self) -> None:
        self.lease.held_by_other = True
        first, second = self.deploy(), self.deploy()
        self.assertEqual(first["jobId"], second["jobId"])
        self.assertEqual(len(self.scheduled), 1)

    def test_a_free_lease_renders_at_once_as_before(self) -> None:
        answer = self.deploy()
        self.assertEqual((answer, self.shell_runs), ({"ok": True, "rendered": 1}, 1))
        self.assertIsNone(self.jobs.status(handler.DEPLOY_RENDER_JOB))
