"""The page-building function's deploy render writes the static files and the listing pages and hands every item page to the build queue's
item-pages pass, which runs in parts; and a lease it takes expires with the invocation (PPY-664fac). Machines on Machines, 2026-12-10: the whole-site
render ran out the function's 900 seconds with nothing written, so the new layout never went live and the lease stayed held for half an hour."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from papyrus_content.projection.deploy_render import deploy_render_shell  # noqa: E402
from papyrus_content.projection.engine import project_all  # noqa: E402
from procedures.newsroom.tests.incremental_site import Site, add_item  # noqa: E402
from procedures.newsroom.tests import test_publish_jobs  # noqa: E402
from procedures.newsroom.tests.tenant_support import dedicated_call  # noqa: E402

handler = test_publish_jobs.handler


def quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


class DeployRenderShellTest(unittest.TestCase):
    def test_the_shell_writes_the_static_files_and_listings_and_no_item_page(self) -> None:
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        site = Site("feed", Path(work.name))
        for number in range(4):
            add_item(site, f"item-{number}", f"seed-{number}", date=f"2026-01-{number + 1:02d}")
        everything = quiet(project_all, site.context)
        item_pages = {key for summary in site.context.source.site_index().items for key in site.projector.item_page_paths(summary)}
        for entry in site.store.list():   # an empty store: what a deploy render finds after a theme change touched every page
            site.store.delete(entry.key)
        report = quiet(deploy_render_shell, site.context)
        self.assertTrue(report.ok)
        self.assertTrue(report.render.written)
        self.assertFalse(set(report.render.written) & item_pages, "no item page is rendered here; the queued pass does them")
        listings = set(site.projector.listing_inputs(site.context.source.site_index()))
        static = set(site.projector.static_files())
        self.assertTrue(listings and listings <= set(report.render.written), "every listing page is written")
        self.assertTrue(static <= set(report.render.written) | set(report.render.unchanged), "and every static file")
        self.assertTrue(set(report.render.written) <= set(everything.written) | static)


class DeployRenderTaskTest(unittest.TestCase):
    def setUp(self) -> None:
        self.case = test_publish_jobs.AsynchronousPublishTest("test_the_publish_answers_with_a_job_and_builds_nothing_itself")   # its lock table, client and recorders
        self.case.setUp()
        self.addCleanup(self.case.tearDown)

    def test_the_deploy_render_asks_for_the_item_pages_pass_instead_of_rendering_every_item_page(self) -> None:
        report = mock.Mock(ok=True, render=SimpleNamespace(unpurged=[]))
        report.to_dict.return_value = {"ok": True}
        context = SimpleNamespace(writer=None, invalidate=None)
        with mock.patch.object(handler, "projection_context", return_value=context), \
                mock.patch.object(handler, "ensure_publication_from_environment"), mock.patch.object(handler, "ensure_item_languages", return_value={}), \
                mock.patch.object(handler, "ensure_item_decks", return_value={}), mock.patch.object(handler, "ensure_localize_flags_closed", return_value={}), \
                mock.patch.object(handler, "ensure_rules_are_a_list", return_value={}), mock.patch.object(handler, "ensure_retired_list_fields_removed", return_value={}), mock.patch.object(handler, "ensure_default_editorial_policies"), \
                mock.patch.object(handler, "drift_metric_line", return_value=""), mock.patch.object(handler, "deploy_render_shell", return_value=report) as shell:
            with dedicated_call():
                quiet(handler.run_deploy_render_task, self.case.client)
        self.assertTrue(shell.called)
        self.assertEqual(self.case.scheduled, [{"task": "drain"}])   # one drain: waiting stories first, then the item pages in parts
        self.assertEqual(self.case.jobs_status("__item-pages__")["state"], "queued")


class LeaseBoundToInvocationTest(unittest.TestCase):
    def test_a_context_built_in_an_invocation_bounds_its_lease_to_the_invocation_end(self) -> None:
        lease = SimpleNamespace(expires_by=None)
        built = SimpleNamespace(lease=lease, defer_follow_up=False)
        invocation = SimpleNamespace(get_remaining_time_in_millis=lambda: 900_000, invoked_function_arn=None)
        started = time.time()
        with mock.patch.object(handler, "context_from_environment", return_value=built), mock.patch.object(handler, "_handle", side_effect=lambda event, context: handler.projection_context(None)):
            handler.handler({"projectionTask": {"task": "noop"}}, invocation)
        self.assertAlmostEqual(lease.expires_by, started + 900 + handler.LEASE_GRACE_SECONDS, delta=5)


if __name__ == "__main__":
    unittest.main()
