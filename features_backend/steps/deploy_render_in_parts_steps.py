from __future__ import annotations

import contextlib
import io
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import boto3
from behave import given, then, when
from moto import mock_aws

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures/newsroom/tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.deploy_render import deploy_render_shell  # noqa: E402
from procedures.newsroom.tests.tenant_support import dedicated_call  # noqa: E402
from papyrus_content.projection.lease import ProjectionLease  # noqa: E402
from procedures.newsroom.tests import test_publish_jobs  # noqa: E402
from procedures.newsroom.tests.incremental_site import Site, add_item  # noqa: E402

handler = test_publish_jobs.handler


def _quiet(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


@given("a site of four published stories with nothing stored")
def step_site(context) -> None:
    work = tempfile.TemporaryDirectory()
    context.add_cleanup(work.cleanup)
    site = Site("feed", Path(work.name))
    for number in range(4):
        add_item(site, f"item-{number}", f"seed-{number}", date=f"2026-01-{number + 1:02d}")
    for entry in site.store.list():
        site.store.delete(entry.key)
    context.site = site
    case = test_publish_jobs.AsynchronousPublishTest("test_the_publish_answers_with_a_job_and_builds_nothing_itself")
    case.setUp()
    context.add_cleanup(case.tearDown)
    context.jobs_case = case


@when("the function's deploy render runs")
def step_deploy(context) -> None:
    site, rendered = context.site, {}

    def shell(projection):
        rendered["report"] = _quiet(deploy_render_shell, site.context)
        return rendered["report"]

    with mock.patch.object(handler, "projection_context", return_value=SimpleNamespace(writer=None, invalidate=None)), \
            mock.patch.object(handler, "ensure_publication_from_environment"), mock.patch.object(handler, "ensure_item_languages", return_value={}), \
            mock.patch.object(handler, "ensure_item_decks", return_value={}), mock.patch.object(handler, "ensure_localize_flags_closed", return_value={}), \
            mock.patch.object(handler, "ensure_rules_are_a_list", return_value={}), mock.patch.object(handler, "ensure_retired_list_fields_removed", return_value={}), mock.patch.object(handler, "ensure_default_editorial_policies"), \
            mock.patch.object(handler, "drift_metric_line", return_value=""), mock.patch.object(handler, "deploy_render_shell", side_effect=shell):
        with dedicated_call():
            _quiet(handler.run_deploy_render_task, context.jobs_case.client)
    context.report = rendered["report"]


@then("every listing page and static file is written")
def step_shell_written(context) -> None:
    site, written = context.site, set(context.report.render.written)
    listings = set(site.projector.listing_inputs(site.context.source.site_index()))
    assert listings and listings <= written, sorted(listings - written)
    assert set(site.projector.static_files()) <= written | set(context.report.render.unchanged)


@then("no item page is written by the deploy render itself")
def step_no_item_pages(context) -> None:
    site = context.site
    item_pages = {key for summary in site.context.source.site_index().items for key in site.projector.item_page_paths(summary)}
    assert item_pages and not (item_pages & set(context.report.render.written)), sorted(item_pages & set(context.report.render.written))


@then("the item-pages pass is queued for the build queue, with one drain asked for")
def step_pass_queued(context) -> None:
    case = context.jobs_case
    assert case.jobs_status("__item-pages__")["state"] == "queued"
    assert "__item-pages__" in case.jobs.queued_items()
    assert case.scheduled == [{"task": "drain"}], case.scheduled


@given("a projection lease taken by a function invocation with fifteen minutes left")
def step_lease(context) -> None:
    moto = mock_aws()
    moto.start()
    context.add_cleanup(moto.stop)
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="papyrus-projection-locks", KeySchema=[{"AttributeName": "publication", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "publication", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST",
    )
    clock = SimpleNamespace(now=1_000_000.0)
    context.clock, context.lock_table = clock, table
    lease = ProjectionLease(table, "site-bucket", owner="lambda", clock=lambda: clock.now, sleep=lambda seconds: setattr(clock, "now", clock.now + seconds), jitter=lambda: 1.0)
    built = SimpleNamespace(lease=lease, defer_follow_up=False)
    invocation = SimpleNamespace(get_remaining_time_in_millis=lambda: 900_000, invoked_function_arn=None)
    with mock.patch.object(handler, "context_from_environment", return_value=built), mock.patch.object(handler, "time", SimpleNamespace(time=lambda: clock.now, monotonic=lambda: clock.now)), \
            mock.patch.object(handler, "_handle", side_effect=lambda event, invoked: handler.projection_context(None)):
        handler.handler({"projectionTask": {"task": "noop"}}, invocation)
    context.ends_at = clock.now + 900
    lease.acquire()
    context.lease = lease


@when("the invocation is stopped by its timeout without letting go")
def step_stopped(context) -> None:
    context.clock.now += 600
    context.lease.renew(force=True)   # it renewed while it ran
    context.renewed_expiry = int(context.lock_table.get_item(Key={"publication": "site-bucket"})["Item"]["expiresAt"])
    context.clock.now = context.ends_at   # and was stopped: no release


@then("another projection can take the lease thirty seconds after the invocation's end")
def step_successor(context) -> None:
    clock = context.clock
    clock.now = context.ends_at + handler.LEASE_GRACE_SECONDS + 1
    successor = ProjectionLease(context.lock_table, "site-bucket", owner="next", wait_seconds=5, clock=lambda: clock.now, sleep=lambda seconds: None, jitter=lambda: 1.0)
    successor.acquire()
    assert context.lock_table.get_item(Key={"publication": "site-bucket"})["Item"]["owner"] == "next"


@then("renewing the lease never moved its expiry past that point")
def step_capped(context) -> None:
    assert context.renewed_expiry == int(context.ends_at + handler.LEASE_GRACE_SECONDS), (context.renewed_expiry, context.ends_at)
