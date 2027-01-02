from __future__ import annotations

import json
import os
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any

from papyrus_content import request_meter
from papyrus_content.edge_invalidation import distribution_ids_from_environment, invalidate_revalidated_paths
from papyrus_content.graphql_authoring import create_authoring_client
from papyrus_content.tenant_context import acting_for, build_event_tenant_context, build_invocation_tenant_context, current_tenant_context
from papyrus_content.markus_renderer.body_features import install_body_features
from papyrus_content.markus_renderer.derive import derive_body
from papyrus_content.projection.deploy_render import deploy_render_shell, drift_metric_line, queued_metric_line
from papyrus_content.projection.freshness import FRESHNESS_TASK, check as freshness_check, metric_line as freshness_metric_line
from papyrus_content.projection.lease import ProjectionLeaseHeld
from papyrus_content.projection.publish_jobs import DEFERRED_TASK_PREFIX, DONE, FAILED, QUEUED, RESUME_AFTER, RUNNING, publish_jobs_from_environment
from papyrus_content.projection.engine import project, project_all, project_item_pages
from papyrus_content.projection.draft_trigger import DRAFT_PREVIEW_TASK, needs_build
from papyrus_content.story_types import draft_previews_on
from papyrus_content.page_refresh.operations import BY_NAME as PAGE_REFRESH_OPERATIONS, run_operation as run_page_refresh, validate as validate_page_refresh
from papyrus_content.page_refresh.budget import DRY_RUN_ABOVE, budget_from_environment
from papyrus_content.page_refresh.service import RefreshError, RefreshService
from papyrus_content.home_page.runtime import stores_for as home_page_stores_for
from papyrus_content.home_page.task import TASK_NAME as HOME_PAGE_SNAPSHOT_TASK, home_page_settings_of, run_home_page_snapshot
from papyrus_content.projection.story_stars_task import TASK_NAME as STORY_STARS_TASK, run_story_stars_task
from papyrus_content.reader_steering.task import TASK_NAME as READER_SNAPSHOT_TASK, run_reader_snapshot
from papyrus_content.projection.runtime import (
    DEAD_LETTER_QUEUE_ENV,
    EDGE_DISTRIBUTION_ENV,
    context_from_environment,
    invalidation_enabled,
    targeted_invalidation,
    projection_configured,
    public_item_url,
    render_body_preflight,
    render_preflight,
    site_body_features,
)
from papyrus_content.rebuild_trigger import (
    DEFAULT_STAGING_BRANCH,
    reader_target_from_environment,
    trigger_pretext_revalidation,
    trigger_rebuild,
    trigger_staging_build,
)
from papyrus_content.publication_cadence import cadence_from_environment
from papyrus_content.story_reporting import save_story_version
from papyrus_content.story_schedule import save_note as schedule_save_note, TASK_NAME as PUBLISH_SCHEDULED_TASK, Caller, ScheduleError, ScheduleService, run_operation as run_schedule_operation, scheduler_from_environment, ZONE_ENV as PUBLICATION_ZONE_ENV
from papyrus_content.live_schema import wait_for_live_schema
from papyrus_content.publication import ensure_publication_from_environment
from papyrus_content.editorial_checks import GraphQLEditorialStore, ensure_default_policies
from papyrus_content.item_deck_backfill import ensure_item_decks
from papyrus_content.item_language_backfill import ensure_item_languages
from papyrus_content.localize.legacy_flags import ensure_localize_flags_closed
from papyrus_content.announcements.records_door import FIELD as RECORDS_DOOR_FIELD, handle as handle_records_door
from papyrus_content.list_cadence.store import RetiredListFieldsFailed, ensure_retired_list_fields_removed
from papyrus_content.announcements.rules_migration import RetiredSettingsFailed, RulesMigrationFailed, ensure_retired_settings_removed, ensure_rules_are_a_list, site_name
from papyrus_content.reference_intake import IntakeError, intake_email_submission_references, intake_references
from papyrus_content.publishing import PUBLISHED_TASK_KEY
from papyrus_content.localize.dispatch import PUBLISH_TASK as PUBLISH_LOCALIZATION_TASK
from papyrus_content.publishing import (
    ItemFields,
    PublishError,
    publish_item,
    published_item_id_for,
    save_item,
    unpublish_item,
    utc_now_iso,
)


# Save and publish validate a body with the features of the projector that renders the page.
install_body_features(site_body_features)


def parse_input(raw: Any) -> dict:
    parsed = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    if not isinstance(parsed, dict):
        raise PublishError("invalid-input", "The input must be a JSON object.")
    return parsed


def authoring_client():
    """The authoring client of the call being served. Its tenant is the one in the context the handler built from the event, never the environment's."""
    client, _claims = create_authoring_client(current_tenant_context().tenant_id)
    return client


def actor_from_event(event: dict) -> str:
    identity = event.get("identity") or {}
    return identity.get("username") or identity.get("sub") or "unknown"


def person_from_event(event: dict) -> str | None:
    """The signed-in newsroom user (a Cognito user pool identity) behind the call, or None for IAM, a direct invoke or anything else.
    Publishing as a person is that person's approval, so an editor is not blocked by their own publish gate."""
    identity = event.get("identity") or {}
    return identity.get("sub") if identity.get("sub") and identity.get("issuer") else None


def failure_response(error: PublishError) -> dict:
    if error.errors:
        errors = [body_error.to_dict() for body_error in error.errors]
    else:
        errors = [{"code": error.code, "message": error.message, "line": None}]
    response = {"ok": False, "errors": errors}
    if error.details:
        response["details"] = error.details   # e.g. {"openSteps": [{"key", "label"}]} for checklist-open
    return response


def derive_markus_action(arguments: dict) -> dict:
    derivation = derive_body(arguments.get("frontMatterYaml"), arguments.get("bodyMarkus") or "")
    if not derivation.ok:
        return {"ok": False, "features": site_body_features().to_dict(), "errors": [body_error.to_dict() for body_error in derivation.errors]}
    response = {
        "ok": True,
        "features": site_body_features().to_dict(),
        "bodyIrBytes": len(json.dumps(derivation.body_ir, separators=(",", ":")).encode("utf-8")),
        "errors": [],
        "warnings": [body_error.to_dict() for body_error in derivation.warnings],   # e.g. an equation shown as TeX, or a video on a site with embeds off
    }
    if arguments.get("includeIr") is True:
        response["bodyIr"] = derivation.body_ir
    return response


PROJECTION_TASK_KEY = "projectionTask"
SEARCH_DOCUMENT_ENSURE_TASK, SEARCH_DOCUMENT_BUILD_TASK = "search-document-ensure", "search-document-build"   # papyrus_content/search_document/ensure.py
HOME_PAGE_SNAPSHOT_WORKERS = 8
# A publish answered before its pages are built (PPY-3acc8d): how long a build waits for a busy site before it leaves its story queued for the
# lease holder (and Lambda's retry) instead of blocking for the default two minutes; and how long a publish that projects inline waits, so its
# answer comes back inside the 30 seconds AppSync allows (a held lease then schedules the build).
QUEUED_LEASE_WAIT_SECONDS = 10.0
INLINE_LEASE_WAIT_SECONDS = 20.0
# A person's or agent's own page refresh (``system pages update-live``, ``stories page refresh``) waits this long for the lease, inside the 30 seconds
# AppSync allows a call. It stands in line ahead of the drain (the lease's waiting marker), which lets go between builds, so the wait is a few seconds.
INTERACTIVE_LEASE_WAIT_SECONDS = 25.0
# How often a long build looks for an interactive task waiting for the lease (one read by key).
INTERACTIVE_CHECK_SECONDS = 2.0
# Draining stops this long before the function's own timeout; what is left is handed to a fresh invocation.
DRAIN_RESERVE_SECONDS = 45.0
ITEM_PAGES_JOB = "__item-pages__"   # the follow-up that renders every item page: one queued run covers every publish before it
DEPLOY_RENDER_JOB = "__deploy-render__"   # the deploy's static files and listing pages (``deploy_render_shell``), queued when a deploy found the site's lease held
DEPLOY_RENDER_TASK = "deploy-render-shell"


# When this invocation ends (``time.time``), from its remaining time: a projection lease taken here never outlives it by more than the grace, so an
# invocation stopped by its timeout (which runs no ``finally``) blocks the site for seconds instead of the lease's 30 minutes (PPY-664fac).
INVOCATION_ENDS_AT: float | None = None
LEASE_GRACE_SECONDS = 30.0
INVOKED_FUNCTION_ARN: str | None = None   # this function's own ARN, from the invocation: the Scheduler's target (an environment variable of it would be a circular reference)


def schedule_service(client) -> ScheduleService:
    """The site's scheduled-publishing service: the publication's time zone and its Scheduler come from the environment the deploy set."""
    zone_name = os.environ.get(PUBLICATION_ZONE_ENV)
    return ScheduleService(client, zone_name=zone_name, scheduler=scheduler_from_environment(invoked_function_arn=INVOKED_FUNCTION_ARN), cadence=cadence_from_environment(zone_name))


def count_first_publication(client, item: dict, item_id: str) -> dict:
    """A Story went live for the first time: add it to the publication's rhythm (the hours of the week it publishes in), which "Suggest a time" learns from. The publish
    has already happened, so a failure is reported in the answer and never undoes it; a site with no time zone or no lock table keeps no rhythm. A new version of a Story
    that is already out, a translation and anything that is not a Story are not first publications."""
    from papyrus_content.content_item_lifecycle import is_story_item_type
    from papyrus_content.localization_publish import original_of

    if item.get("publishedAt") or not is_story_item_type(item.get("type")) or original_of(None, item) is not None:
        return {}
    try:
        store = cadence_from_environment(os.environ.get(PUBLICATION_ZONE_ENV))
        if store is None:
            return {}
        published = client.get_record("Item", item_id) or {}   # the first publication time the publish just wrote
        store.record_first_publication(datetime.fromisoformat(str(published["publishedAt"]).replace("Z", "+00:00")))
    except Exception as error:  # noqa: BLE001 - reported to the caller in the answer
        return {"cadence": {"error": f"{type(error).__name__}: {error}"}}
    return {}


class ProjectionTaskFailed(Exception):
    """Raised by an asynchronous projection task so Lambda retries it and, finally, sends it to the dead letter queue."""


def send_to_projection_dead_letter_queue(task: dict, error: str) -> None:
    queue_url = (os.environ.get(DEAD_LETTER_QUEUE_ENV) or "").strip()
    if not queue_url:
        return
    try:
        import boto3

        boto3.client("sqs").send_message(
            QueueUrl=queue_url, MessageBody=json.dumps({PROJECTION_TASK_KEY: task, "error": error})
        )
    except Exception:  # noqa: BLE001 - the dead letter is best effort; the response already reports the failure
        pass


def stamped_with_tenant(task: dict) -> dict:
    """A task carries the tenant of the call that scheduled it, so a shared stack's later invocation names it (a dedicated stack with no tenant adds nothing)."""
    tenant_id = current_tenant_context().tenant_id
    return {**task, "tenantId": tenant_id} if tenant_id else task


def schedule_projection_task(task: dict, error: str) -> bool:
    """Run a projection task later, in this same function, as an asynchronous invocation.

    The function has an on-failure destination (the dead letter queue), so a task
    that keeps failing ends up there for ``papyrus system pages project --reconcile``.
    """
    task = stamped_with_tenant(task)
    function_name = (os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or "").strip()
    if not function_name:
        send_to_projection_dead_letter_queue(task, error)
        return False
    try:
        import boto3

        boto3.client("lambda").invoke(
            FunctionName=function_name, InvocationType="Event", Payload=json.dumps({PROJECTION_TASK_KEY: task}).encode("utf-8")
        )
        return True
    except Exception as scheduling_error:  # noqa: BLE001 - fall back to the dead letter queue
        send_to_projection_dead_letter_queue(task, f"{error}; scheduling failed: {scheduling_error}")
        return False


REFERENCE_PREVIEW_TASK = "reference-preview"
PREVIEW_RESERVE_SECONDS = 15.0   # what the invocation keeps for writing the preview after the page is read


def schedule_reference_previews(created: dict) -> dict:
    """Ask for the link preview of each Reference this request created, as an asynchronous invocation of this function, once per Reference.

    The creation is the change: nothing scans for References that lack a preview. The invocation does not depend on cloud predictions, the router or any
    schedule, and is retried by Lambda and dead-lettered like every projection task. A Reference that was already recorded is not asked for again."""
    wanted = [row["id"] for row in created.get("references") or [] if row.get("created") and row.get("id")]
    scheduled = sum(1 for reference_id in wanted if schedule_projection_task({"task": REFERENCE_PREVIEW_TASK, "referenceId": reference_id}, "link preview"))
    return {"requested": len(wanted), "scheduled": scheduled, "ok": scheduled == len(wanted)}


def run_reference_preview_task(client, task: dict, lambda_context=None) -> dict:
    """Attach one Reference's preview. A page that could not be read raises, so Lambda retries it and then dead-letters it (the Reference stands without a preview)."""
    from papyrus_content.reference_images import attach_preview_for

    remaining = getattr(lambda_context, "get_remaining_time_in_millis", None)
    budget = max(5.0, remaining() / 1000.0 - PREVIEW_RESERVE_SECONDS) if callable(remaining) else None   # None: no limit but the explorer's own deadline (a test)
    outcome = attach_preview_for(client, str(task["referenceId"]), deadline_seconds=budget)
    if outcome == "failed":
        raise ProjectionTaskFailed(f"The preview of Reference {task['referenceId']} could not be attached.")
    return {"ok": True, "referenceId": task["referenceId"], "preview": outcome}


STORY_OUTRANKS_REFRESH_SECONDS = 300.0   # a published Story that has waited this long for its pages goes before any page refresh standing in line


def oldest_story_wait_seconds(jobs) -> float:
    """How long the oldest queued Story has waited for its pages (0 with none queued): the pass, deferred tasks and a deploy's render are not Stories."""
    stories = [item for item in jobs.queued_items() if not item.startswith("__")]
    asked = jobs.requested_at(stories) if stories else {}
    return max((time.time() - float(moment) for moment in asked.values()), default=0.0)


def projection_context(client):
    context = context_from_environment(client)
    context.defer_follow_up = True
    bound_lease_to_invocation(context)
    jobs = publish_jobs_from_environment()
    lease = getattr(context, "lease", None)
    if jobs is not None and lease is not None and hasattr(lease, "outranks_waiting_marker"):
        lease.outranks_waiting_marker = lambda: oldest_story_wait_seconds(jobs) >= STORY_OUTRANKS_REFRESH_SECONDS
    return context


def bound_lease_to_invocation(context) -> None:
    """The context's lease expires at most ``LEASE_GRACE_SECONDS`` after this invocation ends, however often it is renewed."""
    lease = getattr(context, "lease", None)
    if lease is not None and INVOCATION_ENDS_AT is not None and hasattr(lease, "expires_by"):
        lease.expires_by = INVOCATION_ENDS_AT + LEASE_GRACE_SECONDS


def bulk_projection_context(client):
    """The context for a deploy-time or whole-site render: in targeted mode (the default) it never purges, however few pages it wrote."""
    context = projection_context(client)
    if targeted_invalidation(os.environ):
        context.invalidate = None
    return context


def project_item_action(client, item_id: str, *, unpublished: bool, published_item_id: str | None = None) -> dict:
    """Project one item. ``published_item_id`` is passed only for a real publish (the marker its retry carries). Translations are not asked for here: ``publish_item``
    asks for them itself, so every path that publishes does (``localize.auto.request_after_publish``)."""
    if not projection_configured():
        return {}
    liveness = {} if unpublished else {"live": False}
    task = {"task": "item", "itemId": item_id, "unpublished": unpublished}
    if published_item_id:
        task[PUBLISHED_TASK_KEY] = {"publishedItemId": published_item_id}
    context = projection_context(client)
    shorten_lease_wait(context, INLINE_LEASE_WAIT_SECONDS)
    try:
        report = project(context, item_id, unpublished=unpublished)
    except Exception as error:  # noqa: BLE001 - a projection failure never fails the save
        message = f"{type(error).__name__}: {error}"
        schedule_projection_task(task, message)
        return {**liveness, "projected": False, "paths": [], "error": message}
    response = {"projected": report.ok, "paths": [*report.written, *report.deleted], "itemPaths": list(report.item_paths), "invalidation": log_edge_purge(item_id, context, report, unpublished=unpublished)}
    if not unpublished:
        response["live"] = report.ok
        url = public_item_url(os.environ, report.item_paths, context.projector)
        if url:
            response["url"] = url
        if report.ok and not report.item_paths:
            # Published is recorded, but the site has no page for this Item (a type with no urls.types entry and no section route, or a link-only section).
            response["noPublicPage"] = True
    if not report.ok:
        message = "; ".join(report.errors)
        schedule_projection_task(task, message)
        response["error"] = message
    if report.unpurged:
        response["edgePurged"] = False
        schedule_unpurged_invalidation(report.unpurged)
    if report.invalidation_capped:
        # targeted mode, over publication.cache.maxInvalidationPaths: the first paths were purged, the rest are named and not retried (never `/*`)
        response["edgePurged"] = False
        response["invalidationCapped"] = report.invalidation_capped
    if report.follow_up_item_pages:
        schedule_item_pages(item_id)
    return response


def shorten_lease_wait(context, seconds: float) -> None:
    lease = getattr(context, "lease", None)
    if isinstance(getattr(lease, "wait_seconds", None), (int, float)):
        lease.wait_seconds = min(lease.wait_seconds, seconds)


def waiting_for_lease(context, seconds: float | None, *, ahead_of_drain: bool = False):
    """The context with its lease wait set to ``seconds``. With None the caller is a person or an agent waiting on the answer: the lease takes
    its place in line ahead of the drain (``ProjectionLease.interactive``) and waits ``INTERACTIVE_LEASE_WAIT_SECONDS``. For a background task that nobody waits for, pass its wait.
    ``ahead_of_drain`` keeps that place in line for a long wait too: a page refresh an editor or agent asked for may wait the whole invocation, yet the pass or drain
    holding the lease must still let it in between two builds (a forced re-render of one Story once waited 855 seconds behind them)."""
    lease = getattr(context, "lease", None)
    if not isinstance(getattr(lease, "wait_seconds", None), (int, float)):
        return context
    if seconds is None:
        lease.interactive = True
        lease.wait_seconds = INTERACTIVE_LEASE_WAIT_SECONDS
    else:
        lease.wait_seconds = seconds
        if ahead_of_drain:
            lease.interactive = True
    return context


def interactive_waiting(context) -> bool:
    """Is a person or an agent waiting for this context's lease? One read by key; a context with no lease (a local run) has nobody to wait."""
    lease = getattr(context, "lease", None)
    return lease is not None and lease.interactive_waiting()


PASS_GUARANTEED_SECONDS = 120.0   # the least a part of the item-pages pass runs before a queued Story can stop it
STORY_WAITING_CHECK_SECONDS = 5.0   # how often a long pass over every item page looks at the build queue (one read by key)


def yielding_check(context, every: float = INTERACTIVE_CHECK_SECONDS):
    """A function that says, at most once per ``every`` seconds, whether an interactive task is waiting for this context's lease: for a long build to stop on."""
    last = [time.monotonic()]

    def waiting() -> bool:
        if time.monotonic() - last[0] < every:
            return False
        last[0] = time.monotonic()
        return interactive_waiting(context)

    return waiting


def story_waiting_check(jobs, every: float = STORY_WAITING_CHECK_SECONDS, guaranteed: float = PASS_GUARANTEED_SECONDS):
    """A function that says, at most once per ``every`` seconds, whether a Story (or a deploy's render) is queued behind the pass that is running: for the pass to stop at.
    A deferred task (a snapshot or a page refresh that found the site busy) is not a Story: it is asked for again when the lease is let go, so it never stops the pass.
    Never within ``guaranteed`` seconds of the part's start: a site that publishes steadily still gives the pass that much of every part, and the part saves
    where it stopped, so the pass finishes however busy the site is."""
    started = last = time.monotonic()

    def waiting() -> bool:
        nonlocal last
        if time.monotonic() - started < guaranteed or time.monotonic() - last < every:
            return False
        last = time.monotonic()
        return any(not item.startswith(DEFERRED_TASK_PREFIX) for item in jobs.queued_items() - {ITEM_PAGES_JOB})

    return waiting


def schedule_item_pages(except_item_id: str | None) -> None:
    """Schedule the follow-up that renders every item page again, unless one is already queued: that run reads the site when it starts, so it covers this change too."""
    jobs = publish_jobs_from_environment()
    if jobs is not None:
        job, joined = jobs.request_pass(ITEM_PAGES_JOB)
        if joined:
            return
        schedule_projection_task({"task": "item-pages", "exceptItemId": except_item_id, "jobId": job["jobId"]}, "follow-up")
        return
    schedule_projection_task({"task": "item-pages", "exceptItemId": except_item_id}, "follow-up")


def edge_purge_skip_reason(environment) -> str:
    """Why this function runs no edge purge: the site's own setting, or a distribution it does not know."""
    if (environment.get("PAPYRUS_EDGE_INVALIDATION") or "").strip().lower() == "off":
        return ("purging is off by this site's own setting (publication.cache.invalidation is \"off\"): pages are not purged and are replaced at the edge "
                "when their cache time ends")
    if not (environment.get(EDGE_DISTRIBUTION_ENV) or "").strip():
        return (f"{EDGE_DISTRIBUTION_ENV} is not set on this function, so it does not know the site's CloudFront distribution and purges nothing: a published, updated or "
                "taken-down page stays at the edge until its cache time ends")
    return "no edge purge ran for this build"


def log_edge_purge(item_id: str, context, report, *, unpublished: bool = False) -> dict:
    """One log line for the purge of one build, whatever it did (``ok``, ``skipped``, ``capped`` or ``failed``), so a page that is never purged is seen in the logs."""
    outcome = invalidation_outcome(context, report)
    print(json.dumps({"event": "papyrus_edge_purge", "itemId": item_id, "unpublished": unpublished, "status": outcome["status"], "paths": len(outcome.get("paths") or []),
                      "unpurged": len(outcome.get("unpurgedKeys") or []), "skipped": len(outcome.get("skippedPaths") or []), **({"reason": outcome["reason"]} if outcome.get("reason") else {})}))
    return outcome


def invalidation_outcome(context, report) -> dict:
    """What the edge purge of this projection did, as its own outcome (PPY-2745c1): ``ok``, ``skipped`` (the site's setting or no distribution),
    ``failed`` (retried by the function) or ``capped`` (targeted mode over its cap; the rest is named, never `/*`)."""
    if context.invalidate is None:
        return {"status": "skipped", "reason": edge_purge_skip_reason(os.environ), "paths": []}
    if report.unpurged:
        return {"status": "failed", "reason": "the purge was refused or failed; the function retries it", "paths": [], "unpurgedKeys": list(report.unpurged)}
    if report.invalidation_capped:
        return {"status": "capped", "reason": "more paths than publication.cache.maxInvalidationPaths; the first were purged, the rest were not", "paths": list(report.invalidated), "skippedPaths": list(report.invalidation_capped)}
    return {"status": "ok", "paths": list(report.invalidated)}


def schedule_unpurged_invalidation(keys: list[str]) -> None:
    schedule_projection_task({"task": "invalidate", "keys": keys}, "edge invalidation failed")


PAGE_REFRESH_RERENDER_TASK = "page-refresh-rerender"
EDGE_PURGING_OFF_REASON = "the pages are rebuilt; this site's edge is not purged (publication.cache.invalidation is off), so readers see the new page when its edge cache time ends, within 300 seconds"


def refresh_service(client, who: str = "content-actions", lease_wait: float | None = None) -> RefreshService:
    """The page-refresh operations (``papyrus_content/page_refresh``) over this site's projection context and CloudFront distribution.

    This function is the only place the operations purge: it enforces the per-call path cap and dry-run-first. A caller never needs ``cloudfront:CreateInvalidation`` itself."""
    return RefreshService(
        distribution_id=(os.environ.get(EDGE_DISTRIBUTION_ENV) or "").strip() or None,
        context=lambda: waiting_for_lease(projection_context(client), lease_wait, ahead_of_drain=True),
        budget=budget_from_environment(os.environ),
        public_url=(os.environ.get("PAPYRUS_SITE_PUBLIC_URL") or "").strip() or None,
        purging_off_reason=None if invalidation_enabled(os.environ) else EDGE_PURGING_OFF_REASON,
    )


def rerender_job_key(inputs: dict) -> str:
    """The key of a page re-render's job record: one per distinct request, so the same request while one is queued joins it and a different one does not."""
    parts = [inputs["scope"], inputs.get("storyLineageId") or "", "purge" if inputs.get("invalidate", True) is not False else "no-purge", ",".join(inputs.get("under") or [])]
    return "rerender#" + "#".join(parts)


def rerender_job_outcome(result: dict) -> dict:
    """What a finished re-render job tells its asker: what was written and what the purge did, in the fields the command prints."""
    rendered = result.get("rendered") or {}
    invalidation = result.get("invalidation") or {}
    outcome = {
        "rendered": {"ok": bool(rendered.get("ok")), "count": rendered.get("count", 0), "errors": [str(error) for error in rendered.get("errors") or []]},
        "invalidation": {key: invalidation[key] for key in ("ok", "status", "count", "error") if key in invalidation},
    }
    if rendered.get("itemPages"):
        outcome["rendered"]["itemPages"] = rendered["itemPages"]   # the whole-site re-render goes on in the item-pages pass; the status follows it
    if invalidation.get("status") == "purging-off":
        outcome["note"] = str(invalidation.get("note"))
    if rerender_pages_were_written(result) and invalidation.get("status") == "refused":
        outcome["warning"] = f"the pages were rebuilt, but the purge was refused: {invalidation.get('error')}"
    if not rerender_succeeded(result):
        outcome["error"] = "; ".join(outcome["rendered"]["errors"]) or str(invalidation.get("error") or describe_unexplained_rerender_failure(result))
    return outcome


def rerender_pages_were_written(result: dict) -> bool:
    rendered = result.get("rendered") or {}
    return bool(rendered.get("ok")) and not rendered.get("dryRun")


def rerender_succeeded(result: dict) -> bool:
    return rerender_pages_were_written(result) and (result.get("invalidation") or {}).get("status") != "failed" and bool(result.get("ok") or (result.get("invalidation") or {}).get("status") == "refused")


def describe_unexplained_rerender_failure(result: dict) -> str:
    rendered = result.get("rendered") or {}
    invalidation = result.get("invalidation") or {}
    return (
        f"the re-render ended without success and gave no error: render ok={rendered.get('ok')}, "
        f"{rendered.get('count', 0)} pages written; purge status={invalidation.get('status')}, ok={invalidation.get('ok')}"
    )


def rerender_status_action(inputs: dict) -> dict:
    """``refreshSitePages`` with ``{"operation": "site_rerender_pages", "jobStatus": true}`` and the ``jobKey`` a re-render answered with (or the same request fields): where a page re-render started with ``async`` stands. Reads one record."""
    jobs = publish_jobs_from_environment()
    key = str(inputs.get("jobKey") or (rerender_job_key(inputs) if inputs.get("scope") else ""))
    if not key.startswith("rerender#"):
        return {"ok": False, "operation": "site_rerender_pages", "error": {"code": "invalid_input", "message": "jobKey (the key a re-render answered with) or the scope of the request is required."}}
    if jobs is None:
        return {"ok": True, "operation": "site_rerender_pages", "jobKey": key, "job": {"state": "unknown", "reason": "this site keeps no job records (no projection lock table)"}}
    answer = job_answer(jobs.status(key))
    if key.startswith("rerender#all#"):
        answer = whole_site_job_answer(answer, jobs.status(ITEM_PAGES_JOB))
    return {"ok": True, "operation": "site_rerender_pages", "jobKey": key, "job": answer}


def whole_site_job_answer(answer: dict, item_pages: dict | None) -> dict:
    """A whole-site re-render ends when its item-pages pass ends: until then it is queued or running, and when the pass fails it fails with the pass's reason."""
    if answer.get("state") != DONE or not (answer.get("rendered") or {}).get("itemPages") or item_pages is None:
        return answer
    state = item_pages.get("state")
    if state in (QUEUED, RUNNING):
        return {**answer, "state": state, "resumeAfter": item_pages.get("resumeAfter")}
    outcome = item_pages.get("outcome") or {}
    if state == FAILED:
        return {**answer, "state": FAILED, "error": str(outcome.get("error") or "the item-pages pass failed")}
    return {**answer, "rendered": {**answer["rendered"], "count": answer["rendered"].get("count", 0) + int(outcome.get("written") or 0)}}


def refresh_site_pages_action(arguments: dict, who: str = "content-actions") -> dict:
    """An editor's or agent's page refresh (PPY-105508): the operations the CLI and the MCP tools run, here with the function's own AWS rights.

    Purging is quick and runs now. A re-render of every index page or of the whole site can outlast the request, so once it has passed the
    guard it is scheduled as an asynchronous task that re-renders and then purges what it wrote. A re-render of one Story runs inside the call
    unless the caller asks for ``async`` (the CLI does), which schedules it the same way. A scheduled re-render keeps a job record (``jobKey``,
    ``job``) that ``jobStatus`` reads, so a caller learns how it ended however long it took, and AppSync's 30 s never matter (PPY-4611d5).
    """
    name = str(arguments.get("operation") or "")
    inputs = {key: value for key, value in arguments.items() if key != "operation"}
    if not projection_configured():
        return {"ok": False, "operation": name, "error": {"code": "not_projected", "message": "This site does not project its pages to S3, so there is no edge cache to refresh from here."}}
    operation = PAGE_REFRESH_OPERATIONS.get(name)
    if operation is None:
        return run_page_refresh_handing_on(name, inputs, refresh_service(authoring_client(), who))
    if inputs.pop("jobStatus", False) is True:
        return rerender_status_action(inputs)
    background = inputs.pop("async", False) is True
    try:
        validate_page_refresh(operation, inputs)
    except RefreshError as error:
        return {"ok": False, "operation": name, "error": {"code": error.code, "message": error.message}}
    client = authoring_client()
    service = refresh_service(client, who)
    if name == "site_rerender_pages" and (inputs["scope"] != "story" or background) and not inputs.get("dryRun"):
        if inputs["scope"] == "story" and inputs.get("confirm") is True:
            # The caller has already said yes to the paths, so nothing here needs the plan: working it out reads the whole site (about 40 seconds), longer than a caller waits. A draft is still refused
            # at once, from one read by key; the cap is checked by the task, which ends the job failed with the refusal.
            try:
                service.require_published_story(inputs["storyLineageId"])
            except RefreshError as error:
                return {"ok": False, "operation": name, "error": {"code": error.code, "message": error.message}}
            checked = {"ok": True, "rendered": {"count": None}, "invalidation": {"paths": [], "count": 0, "cost": {}}}
        else:
            checked = run_page_refresh(name, {**inputs, "dryRun": True}, service)   # the guard first: nothing is scheduled that would be refused or is only a preview
            guard = (checked.get("invalidation") or {}).get("guard") or {}
            if checked.get("error") or not checked.get("ok"):
                return checked
            if guard.get("refusal"):
                return {**checked, "ok": False, "dryRun": False, "error": guard["refusal"]}
            if not inputs.get("confirm") and checked["invalidation"]["count"] > DRY_RUN_ABOVE:
                return {**checked, "needsRun": True, "hint": "This was a dry run: more than 5 paths need a second, explicit call. Repeat the same request with --run (confirm: true) to do it."}
        task = {"task": PAGE_REFRESH_RERENDER_TASK, "scope": inputs["scope"], "invalidate": inputs.get("invalidate", True), "forcePaths": inputs.get("forcePaths"), "who": who}
        if inputs.get("storyLineageId"):
            task["storyLineageId"] = inputs["storyLineageId"]
        if inputs.get("under"):
            task["under"] = list(inputs["under"])
        jobs = publish_jobs_from_environment()
        job_fields: dict = {}
        if jobs is not None:
            key = rerender_job_key(inputs)
            job, joined = jobs.request(key, None, queue=False)
            job_fields = {"jobKey": key, "job": {**job_answer(job), "joined": joined}}
            task.update({"jobKey": key, "jobId": job["jobId"]})
        if job_fields.get("job", {}).get("joined") and jobs is not None:
            jobs.touch(task["jobKey"], task["jobId"])   # asked again before the first request started: the one build waits for the asking to stop
        if not (job_fields.get("job", {}).get("joined") or schedule_projection_task(task, "page refresh")):
            if jobs is not None:
                jobs.finish(task["jobKey"], task["jobId"], ok=False, outcome={"error": "the re-render could not be scheduled"})
            return {"ok": False, "operation": name, "error": {"code": "not_scheduled", "message": "The re-render could not be scheduled; nothing was written."}}
        return {
            "ok": True, "operation": name, "dryRun": False, "target": {"scope": inputs["scope"], **({"storyLineageId": inputs["storyLineageId"]} if inputs.get("storyLineageId") else {})}, "scheduled": True, **job_fields,
            "rendered": {"ok": None, "scheduled": True, "requested": (checked.get("rendered") or {}).get("count", 0), "errors": []},
            "invalidation": {"ok": True, "status": "scheduled" if inputs.get("invalidate", True) is not False else "not-requested", "paths": checked["invalidation"]["paths"], "count": checked["invalidation"]["count"], "requests": [], "cost": checked["invalidation"]["cost"]},
        }
    return run_page_refresh_handing_on(name, inputs, service)


def ensure_default_editorial_policies(client) -> None:
    """A deployed site starts with working editorial policies. Never fails the deploy: a problem is logged."""
    try:
        result = ensure_default_policies(GraphQLEditorialStore(execute=client.graphql))
        print(json.dumps({"defaultEditorialPolicies": result}))
    except Exception as error:
        print(json.dumps({"defaultEditorialPoliciesError": str(error)[:500]}))


def run_search_document_ensure() -> dict:
    """The post-deploy step for the search document (``search_document/ensure.py``): one read of the built marker, and the build started in the background when it is absent."""
    from papyrus_content.search_document.ensure import ensure_search_document
    from papyrus_content.search_document.store import SearchDocumentWriter

    result = ensure_search_document(SearchDocumentWriter.in_storage_bucket(), lambda task: schedule_projection_task(task, "the search document is not built"))
    print(json.dumps(result))
    return result


def run_search_document_build(client) -> dict:
    """Build the search document, as ``papyrus system search-document rebuild --write`` does, when the deploy found it absent."""
    from papyrus_content.search_document.ensure import build_search_document
    from papyrus_content.search_document.store import SearchDocumentWriter

    result = build_search_document(client, SearchDocumentWriter.in_storage_bucket(), echo=lambda line: print(f"search-document\t{line}"))
    print(json.dumps(result))
    return result


def run_deploy_render(client) -> dict:
    """The deploy render as the Lambda runs it. This function and what it calls here are one of the entry points of the render's fingerprint
    (``amplify/functions/shared/render-code-hash.mjs``), so a change to them renders the site again and a change to another task does not."""
    wait_for_live_schema(client)   # the deploy that adds attributes updates the schema and this code together; the schema can lag
    return run_deploy_render_task(client)


def _invoke_agent_policy(event: dict) -> dict:
    """A direct invocation of the site's agent-policy function (the writer of the lists), named in ``PAPYRUS_AGENT_POLICY_FUNCTION``."""
    import boto3

    name = (os.environ.get("PAPYRUS_AGENT_POLICY_FUNCTION") or "").strip()
    if not name:
        raise RuntimeError("PAPYRUS_AGENT_POLICY_FUNCTION names no function")
    answer = boto3.client("lambda").invoke(FunctionName=name, InvocationType="RequestResponse", Payload=json.dumps(event).encode("utf-8"))
    if answer.get("FunctionError"):
        raise RuntimeError("the agent-policy function failed")
    return json.loads(answer["Payload"].read())


def run_deploy_render_task(client) -> dict:
    """Render every published page after a backend deploy, then report drift (a dry run: nothing is deleted)."""
    ensure_publication_from_environment(client)
    context = projection_context(client)
    # Before anything reads a language (the render, the editorial policies' checks): rows written before the fields get them, once per site.
    print(json.dumps(ensure_item_languages(client, context.writer, now=utc_now_iso, echo=lambda line: None)))
    # Decks next: a row's deck column is the dek its front matter holds, which older writers did not keep (item_deck_backfill.py).
    print(json.dumps(ensure_item_decks(client, context.writer, now=utc_now_iso, echo=lambda line: None)))
    # The flags an older release raised for held translations have no purpose (no translation is held), once per site (localize/legacy_flags.py).
    print(json.dumps(ensure_localize_flags_closed(client, context.writer, now=utc_now_iso, echo=lambda line: None)))
    # The announcement rules were one object and are a list now (announcements/rules_migration.py): the stored document moves once per site, taking effect now, so no old Story is newly announceable.
    try:
        print(json.dumps(ensure_rules_are_a_list(client, context.writer, now=utc_now_iso)))
    except RulesMigrationFailed as failed:
        # Never fails the deploy: the site's pages do not depend on it. The announcements say the rules are being moved until a later deploy finishes it.
        print(json.dumps({"announcementRulesError": str(failed), "site": failed.site}))
    # A setting that was removed (``settings.RETIRED_SETTINGS``) is taken out of the stored document by the deploy, so no run fails on it and no person has to save the settings again.
    try:
        print(json.dumps(ensure_retired_settings_removed(client)))
    except RetiredSettingsFailed as failed:
        print(json.dumps({"announcementRetiredError": str(failed), "site": failed.site}))
    # The lists are written only by the agent-policy function: the deploy asks it to take a removed field out of the stored lists (list_cadence/store.py), idempotent.
    try:
        print(json.dumps(ensure_retired_list_fields_removed(_invoke_agent_policy, tenant_id=current_tenant_context().tenant_id, site=site_name())))
    except RetiredListFieldsFailed as failed:
        print(json.dumps({"listRetiredError": str(failed), "site": failed.site}))
    ensure_default_editorial_policies(client)
    if targeted_invalidation(os.environ):
        context.invalidate = None  # the default, "targeted": a deploy never purges; pages age out with the HTML lifetime (PPY-2745c1)
    try:
        # The static files and the listing pages now; every item page through the build queue, in parts, so no part outlasts this function.
        report = deploy_render_shell(context)
    except ProjectionLeaseHeld as held:
        # Another projection (a page refresh, a publish) holds the site's lease and a whole-site render takes minutes, so waiting longer than the lease wait would
        # outlast this function. The render is not done and is not called done: it is queued, and the lease holder (or the task scheduled here) renders it as soon as
        # the lease is free. The deploy is not failed for it: the data is deployed and the holder is writing the same site.
        return queue_deploy_render(held)
    return finish_deploy_render(report, publish_jobs_from_environment())


def running_render_version() -> str | None:
    """The render fingerprint of the deploy this function's code belongs to (``PAPYRUS_RENDER_VERSION``, set with the code); None where there is none (a local run)."""
    return (os.environ.get("PAPYRUS_RENDER_VERSION") or "").strip() or None


def needs_newer_code(jobs, item_id: str) -> bool:
    """Does this queued job name a code version other than the one running? Only a deploy's render does, and a newer deploy replaces the name, so another version here is an older drain."""
    if item_id != DEPLOY_RENDER_JOB or running_render_version() is None:
        return False
    required = (jobs.status(DEPLOY_RENDER_JOB) or {}).get("requiresCode")
    return bool(required) and required != running_render_version()


def queue_deploy_render(held: ProjectionLeaseHeld) -> dict:
    """A deploy render that found the lease held waits in the build queue (the one the item-pages pass uses), where a drain builds it before anything else."""
    reason = f"another projection holds the lease until {held.expires_at:.0f} ({held.purpose}, {held.owner})"
    print(queued_metric_line(reason))
    jobs = publish_jobs_from_environment()
    if jobs is None:   # no queue (a local run): the task itself is asked for again
        schedule_projection_task({"task": DEPLOY_RENDER_TASK}, "deploy render")
        return {"ok": True, "queued": reason}
    job, joined = jobs.request(DEPLOY_RENDER_JOB, None)   # a render already queued reads the site when it starts, so it covers this deploy too
    version = running_render_version()
    moved_to_newer_code = joined and version is not None and job.get("requiresCode") != version
    jobs.require_code(DEPLOY_RENDER_JOB, version)   # joined or not: the newest deploy's code is the one that must run it
    if moved_to_newer_code:
        schedule_projection_task({"task": "drain"}, "deploy render waits for the new code")   # the task of the earlier deploy may be running old code right now
    if not joined:
        schedule_projection_task({"task": DEPLOY_RENDER_TASK, "jobId": job["jobId"]}, "deploy render")
    return {"ok": True, "queued": reason, "jobId": job.get("jobId")}


def finish_deploy_render(report, jobs, *, hand_on: bool = True) -> dict:
    """What follows the deploy's shell render, run by the deploy itself or by the drain that took a queued one: the item-pages pass, the drift line, the purge."""
    if jobs is None:
        schedule_item_pages(None)
    else:
        jobs.request_pass(ITEM_PAGES_JOB)   # queued: the one drain below builds waiting stories first, then the item pages in parts
    if hand_on:
        after_release(jobs)   # publishes that arrived during the render were queued; build them now (a drain holds the lease still and builds them itself)
    print(drift_metric_line(report))
    if report.render.unpurged:
        schedule_unpurged_invalidation(report.render.unpurged)
    if not report.ok:
        raise ProjectionTaskFailed("; ".join([*report.render.errors, *report.drift.errors]))
    return report.to_dict()


def build_deploy_render_job(client, context, jobs, job_id: str | None) -> dict:
    """Run a queued deploy render under the lease the caller holds, with its job record kept up to date. The steps before the shell ran in the deploy."""
    request_meter.add_units(1)
    if jobs is not None:
        jobs.take(DEPLOY_RENDER_JOB)
        job_id = jobs.start(DEPLOY_RENDER_JOB, job_id)
    try:
        report = deploy_render_shell(bulk_projection_context_from(context))
        answer = finish_deploy_render(report, jobs, hand_on=False)
    except Exception as error:
        if jobs is not None:
            jobs.finish(DEPLOY_RENDER_JOB, job_id, ok=False, outcome={"error": f"{type(error).__name__}: {error}"[:1000]})
        raise
    if jobs is not None:
        jobs.finish(DEPLOY_RENDER_JOB, job_id, ok=True, outcome={"written": len(report.render.written)})
    return answer


def run_home_page_snapshot_task(client, task: dict | None = None) -> dict:
    """Bring the site's public Reference file up to date. A site whose projection.json has no ``homePage`` setting ignores the task.

    The stream trigger schedules it as ``incremental``: only the Reference rows it recorded as changed are read again, so the cost of a change does not
    grow with the corpus (``papyrus_content/home_page/incremental.py``). Any other run reads the whole corpus and leaves the private state for the next one.
    """
    context = projection_context(client)
    tenant_id = client.tenant_id
    state_store, dirty_store, batch = home_page_stores_for(task or {})
    report = run_home_page_snapshot(
        context,
        client,
        home_page_settings_of(context.projector),
        client_factory=lambda: create_authoring_client(tenant_id)[0],   # worker threads do not inherit the call's context: the tenant is passed in
        workers=HOME_PAGE_SNAPSHOT_WORKERS,
        state_store=state_store,
        dirty=batch,
    )
    if report.get("errors"):
        raise ProjectionTaskFailed("; ".join(report["errors"]))
    if dirty_store is not None and batch is not None:
        dirty_store.acknowledge(batch)  # only after the run succeeded: a failed run is read again from the same list
    return {"ok": True, **report}


def pass_paused_too_long(jobs, result: dict) -> bool:
    """A pass stopped between two parts with nobody running its next part for ``PAUSED_PASS_SWEEP_MINUTES``: its drain met a busy site and went away, and the sweep runs
    only every few minutes, so waiting the full ``SWEEP_AFTER_MINUTES`` would leave a long pass idle for most of its time."""
    paused_for = next((entry["minutes"] for entry in result["waiting"] if entry["itemId"] == ITEM_PAGES_JOB and entry["state"] == QUEUED), None)
    return paused_for is not None and paused_for >= PAUSED_PASS_SWEEP_MINUTES and bool((jobs.status(ITEM_PAGES_JOB) or {}).get(RESUME_AFTER))


def run_freshness_check(*, may_schedule: bool = True) -> dict:
    """The scheduled freshness check (PPY-2d24fe): how long the site's oldest unfinished build has waited, as the metric its alarm watches.
    Reads the lock table by key only. A failure raises, so the invocation is dead-lettered and the dead-letter alarm says so."""
    jobs = publish_jobs_from_environment()
    if jobs is None:
        return {"ok": True, "skipped": "no projection lock table"}
    try:
        for item_id in jobs.requeue_orphaned_deferred_tasks():
            print(json.dumps({"event": "papyrus_deferred_task_requeued", "itemId": item_id}))
    except Exception as error:  # noqa: BLE001 - looking for lost deferred tasks must never stop the measurement and the sweep below
        print(json.dumps({"event": "papyrus_deferred_task_requeue_failed", "error": f"{type(error).__name__}: {error}"[:500]}))
    result = freshness_check(jobs)
    print(freshness_metric_line(result))
    if result["oldestMinutes"] >= SWEEP_AFTER_MINUTES or pass_paused_too_long(jobs, result):
        if may_schedule:
            after_release(jobs)
        else:
            print(json.dumps({"event": "papyrus_freshness_sweep_cannot_schedule_on_shared_stack", "oldestMinutes": result["oldestMinutes"], "waiting": result["waiting"][:10]}))   # whatever is waiting this long lost its holder, or was deferred as the holder let go: ask for it again
    return {"ok": True, **result}


PAUSED_PASS_SWEEP_MINUTES = 2.0
SWEEP_AFTER_MINUTES = 10.0   # the freshness check asks again for work that has waited this long
BUILD_TASKS = ("item", "item-pages", "drain", DEPLOY_RENDER_TASK)   # the tasks that queue themselves in the build queue when the site is busy


def run_page_refresh_handing_on(name: str, inputs: dict, service) -> dict:
    """A person's or agent's page refresh holds the lease while it runs, and a drain that came meanwhile went away busy: on finishing, ask for what is queued."""
    try:
        return run_page_refresh(name, inputs, service)
    finally:
        after_other_holder(publish_jobs_from_environment())


def run_projection_task(task: dict, lambda_context=None) -> dict:
    """An asynchronous projection task. Raising makes Lambda retry it, then send the event to the dead letter queue: only a real error should.

    A site that is busy is not an error. A task that finds the lease held is kept (``defer_projection_task``) and asked for again when the lease is let go, however
    long that takes, so it never uses up its retries on waiting."""
    try:
        answer = _run_projection_task(task, lambda_context)
    except ProjectionLeaseHeld as held:  # another projection of this publication outlasted the wait
        jobs = publish_jobs_from_environment()
        if jobs is None or task.get("task") in BUILD_TASKS:
            raise ProjectionTaskFailed(f"{task.get('task')}: {held}") from held
        return defer_projection_task(jobs, task, held)
    if task.get("task") not in BUILD_TASKS and task.get("task") != FRESHNESS_TASK:
        after_other_holder(publish_jobs_from_environment())
    return answer


def defer_projection_task(jobs, task: dict, held: ProjectionLeaseHeld) -> dict:
    key = jobs.defer_task(task)
    print(json.dumps({"event": "papyrus_projection_task_deferred", "task": task.get("task"), "key": key, "reason": str(held)[:300]}))
    return {"ok": True, "deferred": True, "key": key}


def without_repeated_refreshes(tasks: list[dict]) -> list[dict]:
    """Page refreshes of the same request (one job key) deferred several times are asked for once, the newest: each is a whole build."""
    newest_by_key = {task["jobKey"]: task for task in tasks if task.get("task") == PAGE_REFRESH_RERENDER_TASK and task.get("jobKey")}
    return [task for task in tasks if task.get("task") != PAGE_REFRESH_RERENDER_TASK or not task.get("jobKey") or newest_by_key[task["jobKey"]] is task]


def replay_deferred_tasks(jobs) -> None:
    """Ask again for each task that found the site busy; one that finds it busy again is deferred again."""
    for task in without_repeated_refreshes(jobs.take_deferred_tasks()):
        schedule_projection_task({key: value for key, value in task.items() if key != "tenantId"}, "deferred task")


def _deadline_of(lambda_context) -> float:
    """The time (``time.monotonic``) by which draining must stop, from the invocation's remaining time; an hour when there is none (a test)."""
    remaining = getattr(lambda_context, "get_remaining_time_in_millis", None)
    seconds = remaining() / 1000.0 if callable(remaining) else 3600.0
    return time.monotonic() + seconds - DRAIN_RESERVE_SECONDS


def build_item_job(client, context, jobs, item_id: str, job_id: str | None, *, unpublished: bool = False, published: dict | None = None):
    """Build one item's pages under the lease the caller holds, with its job record kept up to date. Returns the report."""
    request_meter.add_units(1)   # the build budget grows with the Stories built in this invocation, never with the size of the site
    requested_at = None
    if jobs is not None:
        before_this_build = jobs.status(item_id) or {}
        requested_at = None if before_this_build.get("state") == DONE else before_this_build.get("requestedAt")
        jobs.take(item_id)
        job_id = jobs.start(item_id, job_id)
    try:
        report = project(context, item_id, unpublished=unpublished)
    except Exception as error:
        if jobs is not None and job_id:
            jobs.finish(item_id, job_id, ok=False, outcome={"error": f"{type(error).__name__}: {error}"[:1000]})
        raise
    if report.unpurged:
        schedule_unpurged_invalidation(report.unpurged)
    if report.follow_up_item_pages:
        schedule_item_pages(item_id)
    if jobs is not None and job_id:
        outcome = {"paths": [*report.written, *report.deleted], "itemPaths": list(report.item_paths), "unchanged": len(report.unchanged), "invalidation": log_edge_purge(item_id, context, report, unpublished=unpublished)}
        url = public_item_url(os.environ, report.item_paths, context.projector)
        if url:
            outcome["url"] = url
        if not report.ok:
            outcome["error"] = "; ".join(report.errors)
        jobs.finish(item_id, job_id, ok=report.ok, outcome=outcome)
        if requested_at is not None:
            written_at = time.time()
            print(json.dumps({"event": "papyrus_story_pages_built", "itemId": item_id, "requestedAt": requested_at, "writtenAt": round(written_at, 3), "waitSeconds": round(max(0.0, written_at - float(requested_at)), 1), "ok": report.ok, "edgePurge": outcome["invalidation"]["status"]}))
    return report


def build_item_pages_job(client, context, jobs, job_id: str | None, except_item_id: str | None, *, deadline: float | None = None):
    """Render every item page again, in parts: on a large site the whole pass takes longer than the function may run, and a function stopped by its
    timeout never lets go of the lease, so every publish behind it waits for the lease to expire. So the part stops at ``deadline`` (``time.monotonic``),
    puts the job back in the queue to go on where it stopped, and lets go normally; whoever holds the lease next goes on with it."""
    request_meter.add_units(1)
    resume_after = None
    pass_requested_at = None
    if jobs is not None:
        before_this_part = jobs.status(ITEM_PAGES_JOB) or {}
        resume_after, pass_requested_at = before_this_part.get(RESUME_AFTER), before_this_part.get("requestedAt")
        jobs.take(ITEM_PAGES_JOB)
        job_id = jobs.start(ITEM_PAGES_JOB, job_id)
    interactive_interrupted = yielding_check(context)   # a part also ends for an interactive task waiting for the lease; the pass goes on in the next part
    story_interrupted = story_waiting_check(jobs) if jobs is not None else (lambda: False)   # and for a Story queued behind it: a publish never waits for a part to run its whole length
    interrupted = lambda: interactive_interrupted() or story_interrupted()  # noqa: E731
    out_of_time = (lambda: interrupted()) if deadline is None else (lambda: time.monotonic() >= deadline or interrupted())
    if hasattr(context, "tolerate_unrenderable"):
        context.tolerate_unrenderable = True   # one Story that cannot be rendered is reported, never a pass that fails for ever
    try:
        report = project_item_pages(context, except_item_id=except_item_id, after=resume_after, out_of_time=out_of_time)
    except Exception as error:
        if jobs is not None:
            jobs.finish(ITEM_PAGES_JOB, job_id, ok=False, outcome={"error": f"{type(error).__name__}: {error}"[:1000]})
        raise
    if jobs is not None:
        outcome = {"written": len(report.written), **({"unrenderable": report.unrenderable[:20]} if report.unrenderable else {}), **({"error": "; ".join(report.errors)} if not report.ok else {})}
        if not report.ok:
            jobs.finish(ITEM_PAGES_JOB, job_id, ok=False, outcome=outcome)
        elif report.resume_after:   # out of time: the next part goes on after the last item rendered
            jobs.pause(ITEM_PAGES_JOB, job_id, report.resume_after)
            print(json.dumps({"event": "papyrus_item_pages_part", "resumeAfter": report.resume_after, "written": len(report.written)}))
        elif jobs.finish(ITEM_PAGES_JOB, job_id, ok=True, outcome=outcome, unless_rerun=True):
            print(json.dumps({"event": "papyrus_item_pages_finished", "written": len(report.written), "requestedAt": pass_requested_at, "finishedAt": round(time.time(), 3)}))
        else:
            # Asked for again while it ran (or replaced by a newer job, which then changes nothing here): run once more from the start.
            if jobs.pause(ITEM_PAGES_JOB, job_id, None):
                print(json.dumps({"event": "papyrus_item_pages_rerun", "written": len(report.written)}))
    return report


def drain_order(item_id: str) -> tuple[int, str]:
    """A deploy's render first (the static files and listing pages: a deploy that has not rendered is not done, and it is short), then stories, the item-pages
    pass last: a publish never waits behind a pass over the whole site."""
    return ({DEPLOY_RENDER_JOB: 0, ITEM_PAGES_JOB: 2}.get(item_id, 1), item_id)


def oldest_request_first(jobs, waiting: list[str]) -> list[str]:
    """Within each kind of work, the Story that was asked for first is built first, so the wait of every Story is bounded by the ones ahead of it."""
    requested_at = getattr(jobs, "requested_at", None)
    if requested_at is None or len(waiting) < 2:
        return waiting
    asked = requested_at(waiting)
    return sorted(waiting, key=lambda item_id: (drain_order(item_id)[0], asked.get(item_id, 0.0), item_id))


def hand_listing_to(fresh, jobs, item_id: str, listing_memo) -> None:
    """Give a build the listing the last build in this drain read, so the list of published items is read once per drain and not once per build. Only a Story's
    own build takes it, and only if that read began after the Story's job was asked for (``PublishedContentSource._listing_rows``): its row is in it."""
    source = getattr(fresh, "source", None)
    if source is None or not hasattr(source, "listing_memo") or listing_memo is None or item_id in (ITEM_PAGES_JOB, DEPLOY_RENDER_JOB):
        return
    requested_at = (jobs.requested_at([item_id]) or {}).get(item_id)
    if requested_at is None:
        return
    source.listing_memo, source.listing_needed_since = listing_memo, requested_at


def drain_queue(client, context, jobs, deadline: float, *, done: set[str], longest: float = 0.0) -> list[str]:
    """While this invocation holds the lease, build what is queued (publishes that found the site busy), until the deadline. Returns what it built.

    A story is started only while the time left is more than the longest build this invocation has seen (``longest`` is the one the caller ran),
    so no build is cut off by the function's timeout with the lease still held; what is left is handed on (``after_release``). The item-pages
    pass stops at the deadline by itself."""
    if jobs is None:
        return []
    built: list[str] = []
    listing_memo = None
    while time.monotonic() < deadline:
        waiting = sorted((item for item in jobs.queued_items() - done if not item.startswith(DEFERRED_TASK_PREFIX)), key=drain_order)
        waiting = oldest_request_first(jobs, waiting)
        if not waiting:
            break
        item_id = waiting[0]
        if needs_newer_code(jobs, item_id):
            done.add(item_id)   # left queued for a drain that runs the code the deploy brought; this one, older, would write nothing and call it done
            print(json.dumps({"event": "papyrus_render_left_for_newer_code", "itemId": item_id, "running": running_render_version()}))
            continue
        if item_id != ITEM_PAGES_JOB and time.monotonic() + longest >= deadline:
            break
        done.add(item_id)
        fresh = projection_context(client)
        fresh.lease = context.lease   # the hold this invocation already has (nested holds share it)
        hand_listing_to(fresh, jobs, item_id, listing_memo)
        started = time.monotonic()
        try:
            if item_id == ITEM_PAGES_JOB:
                build_item_pages_job(client, bulk_projection_context_from(fresh), jobs, None, None, deadline=deadline)
            elif item_id == DEPLOY_RENDER_JOB:
                build_deploy_render_job(client, fresh, jobs, None)
            else:
                build_item_job(client, fresh, jobs, item_id, None)
                longest = max(longest, time.monotonic() - started)
            built.append(item_id)
        except ProjectionLeaseHeld:
            raise
        except Exception as error:  # noqa: BLE001 - one story that fails must not stop the others; its job says why, and it is retried
            print(json.dumps({"event": "papyrus_publish_drain_failed", "itemId": item_id, "error": f"{type(error).__name__}: {error}"[:500]}))
            # The pass is retried as the pass: as a story task it would "build" an item named __item-pages__ and drop the rest of the pass.
            retry = {"task": {ITEM_PAGES_JOB: "item-pages", DEPLOY_RENDER_JOB: DEPLOY_RENDER_TASK}.get(item_id, "item")}
            if retry["task"] == "item":
                retry["itemId"] = item_id
            schedule_projection_task(retry, f"drain: {error}")
        listing_memo = getattr(getattr(fresh, "source", None), "listing_memo", None)
        try:
            if context.lease is not None:
                context.lease.yield_to_interactive()   # a person's page refresh takes its turn between two builds
        except ProjectionLeaseHeld:
            break   # the interactive task is still running: what is queued stays queued, and the hand-on after release asks for a fresh drain
    return built


def bulk_projection_context_from(context):
    if targeted_invalidation(os.environ):
        context.invalidate = None
    return context


def turned_away(jobs) -> bool:
    """Is anything queued that met a busy site (a build touched after it was asked for, a pass paused part way, a deferred task) and so has no task of its own
    coming? A job untouched since its request still has its own task on the way: that one will find the lease free."""
    for item_id in jobs.queued_items():
        if item_id.startswith(DEFERRED_TASK_PREFIX):
            return True
        job = jobs.status(item_id) or {}
        if job.get(RESUME_AFTER) or float(job.get("updatedAt") or 0) > float(job.get("requestedAt") or 0):
            return True
    return False


def after_other_holder(jobs) -> None:
    """A task that is no build held the lease, and a drain that came meanwhile went away busy: ask for what was turned away. Work that nobody turned away has its own task coming, so
    asking for it too would only double the drains."""
    if jobs is None:
        return
    try:
        if turned_away(jobs):
            after_release(jobs)
    except Exception as error:  # noqa: BLE001 - the freshness sweep asks again
        print(json.dumps({"event": "papyrus_publish_drain_not_scheduled", "error": f"{type(error).__name__}: {error}"[:500]}))


def after_release(jobs) -> None:
    """Something was queued while this invocation was finishing: hand it to a fresh invocation rather than leave it waiting for a retry."""
    if jobs is None:
        return
    try:
        replay_deferred_tasks(jobs)
        if any(not item.startswith(DEFERRED_TASK_PREFIX) for item in jobs.queued_items()):
            schedule_projection_task({"task": "drain"}, "queued publishes")
    except Exception as error:  # noqa: BLE001 - the queued builds' own retries still run
        print(json.dumps({"event": "papyrus_publish_drain_not_scheduled", "error": f"{type(error).__name__}: {error}"[:500]}))


def run_queued_build(client, task: dict, lambda_context=None) -> dict:
    """An ``item``, ``item-pages`` or ``drain`` task: take the lease (waiting a few seconds at most), build, build what else is queued, let go.

    A build that finds the site busy leaves its story queued for whoever holds the lease and fails, so Lambda retries it once later; a retry
    whose job a drain already finished does nothing, and one that finds the site busy again with its story still queued leaves it there."""
    kind = task.get("task")
    jobs = publish_jobs_from_environment()
    item_id = {"item-pages": ITEM_PAGES_JOB, DEPLOY_RENDER_TASK: DEPLOY_RENDER_JOB}.get(kind) or task.get("itemId")
    job_id = task.get("jobId")
    if jobs is not None and item_id and job_id:
        current = jobs.status(item_id)
        if current is not None and current.get("jobId") == job_id and current.get("state") in (DONE, FAILED):
            return {"ok": current.get("state") == DONE, "alreadyBuilt": True, "jobId": job_id, "state": current.get("state")}
    context = bulk_projection_context(client) if kind in ("item-pages", DEPLOY_RENDER_TASK) else projection_context(client)
    if jobs is None:
        # No lock table (a local run): no records, no queue; the engine takes the lease itself, as it always did.
        if kind == DEPLOY_RENDER_TASK:
            return {"ok": True, **build_deploy_render_job(client, context, None, None)}
        if kind == "item-pages":
            report = build_item_pages_job(client, context, None, None, task.get("exceptItemId"))
        elif kind == "item":
            report = build_item_job(client, context, None, item_id, None, unpublished=bool(task.get("unpublished")), published=task.get(PUBLISHED_TASK_KEY))
        else:
            return {"ok": True, "drained": []}
        if not report.ok:
            raise ProjectionTaskFailed("; ".join(report.errors))
        return {"ok": True, "paths": [*report.written, *report.deleted]}
    shorten_lease_wait(context, QUEUED_LEASE_WAIT_SECONDS)
    deadline = _deadline_of(lambda_context)
    report = deploy_answer = None
    built: list[str] = []
    try:
        with context.leased():
            done: set[str] = set()
            longest = 0.0
            if kind == "item-pages":
                # Stories already queued are built first, as a drain builds them: a part runs to the deadline, so a publish queued behind it waits a part.
                done.add(ITEM_PAGES_JOB)
                built = drain_queue(client, context, jobs, deadline, done=done)
                report = build_item_pages_job(client, context, jobs, job_id, task.get("exceptItemId"), deadline=deadline)
            elif kind == DEPLOY_RENDER_TASK:
                done.add(DEPLOY_RENDER_JOB)
                deploy_answer = build_deploy_render_job(client, context, jobs, job_id)
            elif kind == "item":
                started = time.monotonic()
                report = build_item_job(client, context, jobs, item_id, job_id, unpublished=bool(task.get("unpublished")), published=task.get(PUBLISHED_TASK_KEY))
                longest = time.monotonic() - started
                done.add(item_id)
            built += drain_queue(client, context, jobs, deadline, done=done, longest=longest)
    except ProjectionLeaseHeld:
        if jobs is not None and item_id:
            job = jobs.status(item_id) or {}
            state = None if job.get("stale") else job.get("state")
            if job_id and (state in (RUNNING, DONE) or (state == QUEUED and job.get("jobId") != job_id)):
                # Someone else builds this one, or has: the holder's drain started this very job after it was asked for, or a newer request replaced it. Both read
                # what this task would have read, or newer, so there is nothing left to retry (PPY-ad356a).
                if state == QUEUED:
                    jobs.enqueue(item_id)
                return {"ok": True, "queued": state == QUEUED, "coveredBy": job.get("jobId")}
            # The build met a busy site: it stays queued, whoever holds the lease builds it before letting go, and if that holder dies the freshness sweep asks again
            # (``run_freshness_check``). Waiting is not a failure, so it never uses up this task's retries (a retry was once the only backstop, and a site busy for longer
            # than two retries dead-lettered builds that were queued all along: PPY-ad356a, PPY-5e1d47).
            jobs.enqueue(item_id)
            if state not in (QUEUED, RUNNING):
                job, _joined = jobs.request(item_id, None)   # a record of the wait, so the freshness alarm sees a build that is never picked up
            jobs.touch(item_id, job_id or job["jobId"])
            return {"ok": True, "queued": True}
        if kind == "drain":
            return {"ok": True, "busy": True}
        raise
    after_release(jobs)
    if deploy_answer is not None:
        return {"ok": True, "deployRender": deploy_answer, "drained": built}
    if report is None:
        return {"ok": True, "drained": built}
    if not report.ok:
        raise ProjectionTaskFailed("; ".join(report.errors))
    return {"ok": True, "paths": [*report.written, *report.deleted], "drained": built}


def hand_on_item_pages(jobs) -> dict:
    """Ask for the item-pages pass (resumable, in parts) and say which job carries it, so the re-render's status can follow it to its end."""
    if jobs is None:
        schedule_item_pages(None)
        return {"queued": True}
    job, joined = jobs.request_pass(ITEM_PAGES_JOB)
    if not joined:
        schedule_projection_task({"task": "item-pages", "jobId": job["jobId"]}, "page re-render")
    return {"queued": True, "jobId": job.get("jobId")}


RERENDER_QUIET_SECONDS = 10.0   # a request that joins a queued re-render restarts this wait, so a burst of saves of one Story becomes one build
RERENDER_QUIET_LIMIT_SECONDS = 60.0   # however long the asking goes on


def wait_for_quiet_before_rerender(jobs, key: str, job_id: str, *, sleep=None) -> None:
    sleep = sleep or time.sleep
    waited = 0.0
    while waited < RERENDER_QUIET_LIMIT_SECONDS:
        job = jobs.status(key) or {}
        if job.get("jobId") != job_id:
            return
        quiet_for = jobs.clock() - float(job.get("updatedAt") or 0)
        if quiet_for >= RERENDER_QUIET_SECONDS:
            return
        pause = min(RERENDER_QUIET_SECONDS - quiet_for + 0.2, RERENDER_QUIET_LIMIT_SECONDS - waited)
        sleep(pause)
        waited += pause


def run_page_refresh_rerender_task(client, task: dict, lambda_context=None) -> dict:
    """A scheduled page re-render, with its job record kept up to date: running when it starts, done or failed (with the outcome) when it ends.

    Nobody waits for it, so it waits for a busy site as long as the invocation may run (less ``DRAIN_RESERVE_SECONDS``) instead of the two minutes of the
    default: a whole-site projection holds the lease for up to 15 minutes, and a re-render that gave up after two minutes and two retries was lost
    (the 2026-12-15 Bitcoin page)."""
    jobs = publish_jobs_from_environment()
    key, job_id = task.get("jobKey"), task.get("jobId")
    tracked = jobs is not None and bool(key) and bool(job_id)
    if tracked:
        current = jobs.status(key)
        if current is not None and current.get("jobId") == job_id and current.get("state") == DONE:
            return {"ok": True, "alreadyBuilt": True, "jobId": job_id}
        wait_for_quiet_before_rerender(jobs, key, job_id)
        jobs.start(key, job_id)
    whole_site = task["scope"] == "all"
    task_started_at = time.monotonic()
    try:
        # The whole site is never one invocation: a site of three thousand pages outlasts the 15 minutes a function may run, and the retry then finds the
        # lease held. The listing pages are written here (quick); every item page goes through the item-pages pass, which stops at its own deadline and goes on in the next part.
        result = refresh_service(client, task.get("who") or "scheduled", lease_wait=None if lambda_context is None else max(0.0, _deadline_of(lambda_context) - time.monotonic())).rerender("indexes" if whole_site else task["scope"], lineage=task.get("storyLineageId"), invalidate=task.get("invalidate", True) is not False, confirm=True, force_paths=task.get("forcePaths"), under=task.get("under"))
        if whole_site and result["ok"]:
            result = {**result, "rendered": {**result["rendered"], "itemPages": hand_on_item_pages(jobs)}}
    except Exception as error:
        if tracked:
            jobs.finish(key, job_id, ok=False, outcome={"error": f"{type(error).__name__}: {error}"[:1000]})
        raise
    print(json.dumps({"papyrus_rerender_task": {"jobKey": key, "scope": task["scope"], "ok": rerender_succeeded(result), "seconds": round(time.monotonic() - task_started_at, 1), "pagesWritten": (result.get("rendered") or {}).get("count"), "purgeStatus": (result.get("invalidation") or {}).get("status")}}))
    if tracked:
        jobs.finish(key, job_id, ok=rerender_succeeded(result), outcome=rerender_job_outcome(result))
    if rerender_succeeded(result):
        return result
    if (result.get("invalidation") or {}).get("guard", {}).get("refusal"):
        return result   # the guard's verdict (too many paths), now on the job: asking again would only repeat it, so the task is not retried
    raise ProjectionTaskFailed(json.dumps({"rendered": result.get("rendered"), "invalidation": {field: result["invalidation"].get(field) for field in ("status", "error")}}))
    return result


def _run_projection_task(task: dict, lambda_context=None) -> dict:
    client = authoring_client()
    if task.get("task") in ("item", "item-pages", "drain", DEPLOY_RENDER_TASK):
        return run_queued_build(client, task, lambda_context)
    if task.get("task") == DRAFT_PREVIEW_TASK:
        # A Story changed (projection/draft_trigger.py): its draft page is built only when it has no published version; a live Story's page stays as it is.
        if not projection_configured() or not draft_previews_on() or not needs_build(client, task):
            return {"ok": True, "skipped": "published or no projection"}
        return run_queued_build(client, {"task": "item", "itemId": task["itemId"]}, lambda_context)
    if task.get("task") == "all":
        report = project_all(bulk_projection_context(client))
        after_release(publish_jobs_from_environment())
    elif task.get("task") == "deploy-render":
        return run_deploy_render(client)
    elif task.get("task") == SEARCH_DOCUMENT_ENSURE_TASK:
        return run_search_document_ensure()
    elif task.get("task") == SEARCH_DOCUMENT_BUILD_TASK:
        return run_search_document_build(client)
    elif task.get("task") == READER_SNAPSHOT_TASK:
        return run_reader_snapshot(projection_context(client), client, poll_retirements=task.get("retirementPoll") is True).to_dict()
    elif task.get("task") == HOME_PAGE_SNAPSHOT_TASK:
        return run_home_page_snapshot_task(client, task)
    elif task.get("task") == STORY_STARS_TASK:
        result = run_story_stars_task(projection_context(client), client, task)
        if result.get("errors"):
            raise ProjectionTaskFailed("; ".join(result["errors"]))
        return result
    elif task.get("task") == PAGE_REFRESH_RERENDER_TASK:
        return run_page_refresh_rerender_task(client, task, lambda_context)
    elif task.get("task") == PUBLISH_SCHEDULED_TASK:
        return publish_scheduled_action(client, task)
    elif task.get("task") == PUBLISH_LOCALIZATION_TASK:
        return publish_localization_action(client, task)
    elif task.get("task") == REFERENCE_PREVIEW_TASK:
        return run_reference_preview_task(client, task, lambda_context)
    elif task.get("task") == "invalidate":
        invalidate = projection_context(client).invalidate
        if invalidate is None:
            return {"ok": True, "paths": []}
        return {"ok": True, "paths": invalidate(list(task["keys"]))}
    else:
        raise ProjectionTaskFailed(f"Unknown projection task {task.get('task')!r}")
    if report.unpurged:
        schedule_unpurged_invalidation(report.unpurged)
    if not report.ok:
        raise ProjectionTaskFailed("; ".join(report.errors))
    return {"ok": True, "paths": [*report.written, *report.deleted]}


def sync_story_checklist(client, record: dict) -> None:
    """Brings a Story's checklist up to date after a console save (best effort: the save stands whatever happens here)."""
    from papyrus_content.content_item_lifecycle import is_story_item_type
    from papyrus_content.story_checklist import sync_quietly

    if is_story_item_type(record.get("type")):
        sync_quietly(client, record.get("lineageId") or record["id"])


def set_story_step_action(arguments: dict, event: dict) -> dict:
    """Marks one step of a Story's checklist done, skipped, not applicable or open again, as the signed-in person, recorded under the display name of their own
    newsroom profile, read here from the token's subject (``signed_in_person.profile_display_name``); a name in the request is ignored, so nobody can sign a review
    with another person's name.
    ``agent`` names an agent acting through that person's session: the change is recorded as the agent's. An agent in the session does what the person may, reopening a step and closing a review step included
    (Ryan, 2026-12-14); ``onInstructionOf`` (the person) and ``quote`` (their words) are recorded with the change when given."""
    from papyrus_content.signed_in_person import profile_display_name
    from papyrus_content.story_checklist import ACTOR_AGENT, ACTOR_PERSON, ChecklistError, add_note, set_step

    person = person_from_event(event)
    if not person:
        return {"ok": False, "errors": [{"code": "not-signed-in", "message": "Sign in as an editor to change a checklist step.", "line": None}]}
    agent = (arguments.get("agent") or "").strip()
    client = authoring_client()
    from papyrus_content.spime_settings import spime_rollout_at
    from papyrus_content.story_provenance import verified_declaration

    identity = event["identity"]
    who = story_command_caller(identity, client)
    provenance = None
    if arguments.get("provenance") is not None or who.lane == "mcp-session" or spime_rollout_at(client):
        try:
            provenance = verified_declaration(arguments.get("provenance"), lane=who.lane, subject=person, client=client)
            if agent and provenance["actorKind"] != "agent":
                raise ValueError("Declare the agent acting on this checklist change.")
        except ValueError as error:
            return {"ok": False, "errors": [{"code": "invalid-provenance", "message": str(error), "line": None}]}
        agent = provenance.get("agentProduct") or ""
    # A person's name comes from their own profile, read here from the token's subject; a name in the request is never used (signed_in_person.py).
    label = agent or profile_display_name(client, person) or (event.get("identity") or {}).get("username") or "editor"
    actor = {"kind": ACTOR_AGENT if agent else ACTOR_PERSON, "label": label, "sub": person, "provenance": provenance}
    try:
        if not arguments.get("state"):   # no state: a note on the step, whatever its state, changing nothing else
            row = add_note(client, arguments["lineageId"], arguments["stepKey"], arguments.get("note") or "", actor=actor)
        else:
            row = set_step(
                client, arguments["lineageId"], arguments["stepKey"], arguments["state"], actor=actor,
                reason=arguments.get("reason"), note=arguments.get("note"), evidence=arguments.get("evidence"),
                instruction={"person": arguments.get("onInstructionOf"), "quote": arguments.get("quote")},
            )
    except ChecklistError as error:
        return {"ok": False, "errors": [{"code": error.code or "checklist-rejected", "message": str(error), "line": None}]}
    return {"ok": True, "step": {"stepKey": row["stepKey"], "state": row["state"], "changedAt": row.get("changedAt")}}


def copy_edit_flags_action(arguments: dict, event: dict) -> dict:
    """The flags the copy-edit step of one Story waits on, as ``stories procedure show`` lists them: open (they ask for a decision) and dismissed (with the reason, who, when)."""
    from papyrus_content.finding_dismissals import UnknownVersion, copy_edit_flags

    if not person_from_event(event):
        return {"ok": False, "errors": [{"code": "not-signed-in", "message": "Sign in as an editor to see the copy-edit flags.", "line": None}]}
    try:
        return {"ok": True, **copy_edit_flags(authoring_client(), arguments["lineageId"])}
    except UnknownVersion as error:
        return {"ok": False, "errors": [{"code": "not-found", "message": str(error), "line": None}]}


def dismiss_finding_action(arguments: dict, event: dict) -> dict:
    """Dismisses one flag of a version's stored check with a reason, as the signed-in person: the same ``dismiss_on_version`` that ``papyrus guidelines findings dismiss``
    runs. The person's name comes from their own profile, never from the request (as in ``set_story_step_action``)."""
    from datetime import datetime, timezone

    from papyrus_content.finding_dismissals import UnknownVersion, dismiss_on_version
    from papyrus_content.signed_in_person import profile_display_name

    person = person_from_event(event)
    if not person:
        return {"ok": False, "errors": [{"code": "not-signed-in", "message": "Sign in as an editor to dismiss a flag.", "line": None}]}
    client = authoring_client()
    label = profile_display_name(client, person) or (event.get("identity") or {}).get("username") or "editor"
    try:
        outcome = dismiss_on_version(client, arguments["itemId"], finding_id=arguments["findingId"], reason=arguments.get("reason") or "", by=label, kind="person",
                                     at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
    except UnknownVersion as error:
        return {"ok": False, "errors": [{"code": "not-found", "message": str(error), "line": None}]}
    except ValueError as error:
        return {"ok": False, "errors": [{"code": "flag-rejected", "message": str(error), "line": None}]}
    return {"ok": True, **outcome}


def save_item_draft_action(arguments: dict, actor: str, approved_by: str | None = None) -> dict:
    client = authoring_client()
    if arguments.get("id") and current_tenant_context().mode == "shared" and client.get_record("Item", arguments["id"]) is None:
        # A shared stack's editor names a story it can see: an id that is not the tenant's answers "not found" and writes nothing
        # (a missing row and another tenant's row are indistinguishable to a tenant client, and neither is created here).
        raise PublishError("not-found", "That story was not found.")
    from papyrus_content.spime_settings import spime_rollout_at
    history_enabled = bool(spime_rollout_at(client))
    if arguments.get("newVersion") and arguments.get("id") and not history_enabled:
        existing = client.get_record("Item", arguments["id"])
        if existing is None:
            raise PublishError("not-found", "That story was not found.")
        try:
            record = save_story_version(
                client,
                existing.get("lineageId") or existing["id"],
                front_matter_yaml=arguments.get("frontMatterYaml"),
                body_markus=arguments.get("bodyMarkus") or "",
                actor=actor,
                change_reason=arguments.get("changeReason") or "edited in the newsroom",
                item_type=arguments.get("type") or None,
            )
        except ValueError as error:
            raise PublishError("story-not-saved", str(error)) from error
        sync_story_checklist(client, record)
        scheduled_note = schedule_save_note(client, record)   # a scheduled Story hears now, not at the time, that this version would not publish
        return {
            "ok": True,
            "item": {
                "id": record["id"],
                "contentHash": record["contentHash"],
                "status": record["status"],
                "slug": record["slug"],
                "versionNumber": record.get("versionNumber"),
            },
            **({"scheduleNote": scheduled_note} if scheduled_note else {}),
        }
    live = client.get_record("Item", arguments["id"]) if arguments.get("id") else None
    if live is not None and not arguments.get("newVersion"):
        if live.get("status") == "published" and live.get("type") != arguments["type"]:
            # Saving in place republishes the page at once, which would move its address under readers without anyone choosing it.
            raise PublishError(
                "type-locked",
                f"This story is live as the type {live.get('type')}. Save it as a new version to change its type: the live address moves only when that version is published.",
            )
        if live.get("status") == "published":
            # Saving a published item in place republishes it as it is saved, so its page is checked before anything is written.
            render_body_preflight(arguments.get("frontMatterYaml"), arguments.get("bodyMarkus") or "")
    fields = ItemFields(
        type=arguments["type"],
        slug=arguments["slug"],
        section=arguments.get("section"),
        front_matter_yaml=arguments.get("frontMatterYaml"),
        body_markus=arguments.get("bodyMarkus") or "",
        aliases=list(arguments.get("aliases") or []),
        id=arguments.get("id"),
    )
    if live is not None and history_enabled:
        from papyrus_content.spime_console import save_console_revision
        record = save_console_revision(client, live, fields, actor=actor, reason=arguments.get("changeReason") or "edited in the newsroom",
                                      expected_hash=arguments.get("expectedContentHash"), separate=bool(arguments.get("newVersion")))
    else:
        record = save_item(client, fields, actor=actor, expected_content_hash=arguments.get("expectedContentHash"))
    sync_story_checklist(client, record)   # a Story the editor creates here gets its checklist; one they change catches up with the template
    response = {
        "ok": True,
        "item": {
            "id": record["id"],
            "contentHash": record["contentHash"],
            "status": record["status"],
            "slug": record["slug"],
            "versionNumber": record.get("versionNumber"),
        },
    }
    republish = live and live.get("status") == "published" and not arguments.get("newVersion")
    if republish and projection_configured():
        from papyrus_content.spime_publication import PublicationActivity
        published = publish_item(client, record["id"], actor=actor, approved_by=approved_by, publication_activity=PublicationActivity.for_site(client))
        response["item"]["status"] = "published"
        response["item"]["versionNumber"] = published.version_number
        response.update(project_item_action(client, record["id"], unpublished=False))
    return response


def site_triggers_for(client, item_id: str) -> dict:
    triggers: dict = {}
    reader_app_id, reader_branch = reader_target_from_environment()
    revalidate_base_url = (os.environ.get("PAPYRUS_REVALIDATE_BASE_URL") or "").strip()
    if revalidate_base_url:
        try:
            item = client.get_record("Item", item_id) or {}
            slugs = [item["slug"]] if item.get("slug") else []
            revalidated = trigger_pretext_revalidation(slugs, None, base_url=revalidate_base_url)
            triggers["revalidated"] = revalidated if revalidated is not None else {"ok": False, "reason": "not-configured"}
            distribution_ids = distribution_ids_from_environment(os.environ)
            if distribution_ids and revalidated is not None:
                triggers["edgeInvalidated"] = invalidate_revalidated_paths(distribution_ids, revalidated)
        except Exception as error:  # noqa: BLE001 - a trigger failure never fails the publish
            triggers["revalidated"] = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    if reader_app_id:
        triggers["rebuild"] = trigger_rebuild(reader_app_id=reader_app_id, reader_branch=reader_branch)
    return triggers


def job_answer(job: dict | None) -> dict:
    """What a caller is told about a build: its job id and state, and once it ended, its outcome (pages, the page's URL, the edge purge, an error)."""
    if not job:
        return {"state": "unknown"}
    found = {key: job[key] for key in ("jobId", "state", "version", "requestedAt", "startedAt", "finishedAt", "stale") if key in job}
    found.update(job.get("outcome") or {})
    return found


def projection_status_action(arguments: dict) -> dict:
    """``publishItem`` with ``{"id", "jobStatus": true}``: where the build of this story's pages stands. Reads one record; changes nothing."""
    if not projection_configured():
        return {"ok": True, "projection": {"state": "not-applicable"}}
    jobs = publish_jobs_from_environment()
    if jobs is None:
        return {"ok": True, "projection": {"state": "unknown", "reason": "this site keeps no build records (no projection lock table)"}}
    client = authoring_client()
    candidate = client.get_record("Item", arguments["id"]) or {}
    job = jobs.status(arguments["id"])
    answer = job_answer(job)
    if job is not None and job.get("state") in (QUEUED, RUNNING) and not job.get("stale"):
        answer["queued"] = arguments["id"] in jobs.queued_items() if job.get("state") == QUEUED else False
    return {"ok": True, "itemId": arguments["id"], "lineageId": candidate.get("lineageId"), "projection": answer}


def start_projection_job(client, item_id: str, *, version: int | None, published_item_id: str | None, unpublished: bool = False, queue_only: bool = False) -> dict:
    """Start building a story's pages (or, for ``unpublished``, taking them down) in the background, or join the build already queued or running for it.
    Returns what the caller is told. The build decides from the stored state whether the page stays or goes, so a queued unpublish is built by the same drain."""
    context = projection_context(client)
    summary = context.source.published_summary(item_id)
    item_paths = list(context.projector.item_page_paths(summary)) if summary is not None else []
    answer: dict = {"projected": None, "scheduled": True, "itemPaths": item_paths, "live": False}
    url = public_item_url(os.environ, item_paths, context.projector)
    if url:
        answer["url"] = url
    task = {"task": "item", "itemId": item_id, "unpublished": unpublished}
    if published_item_id:
        task[PUBLISHED_TASK_KEY] = {"publishedItemId": published_item_id}
    jobs = publish_jobs_from_environment()
    if jobs is None:
        if queue_only:
            raise ValueError("A batch publish needs the site's publish job records, and this site keeps none; publish the Stories one at a time.")
        answer["projection"] = {"state": "scheduled" if schedule_projection_task(task, "publish") else "not-scheduled"}
        return answer
    job, joined = jobs.request(item_id, version, announce={"publishedItemId": published_item_id} if published_item_id else None)
    if queue_only:
        # A batch (PPY: one projection per batch): the job is queued and no build is started for it. The batch's one drain builds every queued Story under one hold of the lease.
        answer["projection"] = {**job_answer(job), "joined": joined, "queued": True}
        return answer
    if not joined:
        if not schedule_projection_task({**task, "jobId": job["jobId"]}, "publish"):
            jobs.finish(item_id, job["jobId"], ok=False, outcome={"error": "the build could not be started"})
            job = jobs.status(item_id)
    answer["projection"] = {**job_answer(job), "joined": joined}
    return answer


def drain_publish_queue_action() -> dict:
    """``publishItem`` with ``{"drain": true}``: build every queued Story in one invocation under one hold of the lease (``run_queued_build`` drains the queue). A batch publish
    queues each Story with ``queueOnly`` and asks for this once, so a backfill of N Stories takes the lease once, never N times against a deploy."""
    if publish_jobs_from_environment() is None:
        raise ValueError("A batch publish needs the site's publish job records, and this site keeps none; publish the Stories one at a time.")
    return {"ok": True, "scheduled": bool(schedule_projection_task({"task": "drain"}, "batch publish"))}


def public_correction(arguments: dict) -> dict | None:
    """Accept only a separately authored public statement and optional publishable source link."""
    from papyrus_content.spime_publication import correction_details

    return correction_details(arguments.get("publicCorrection"), arguments.get("publicEvidenceUrl"), arguments.get("publicEvidenceLabel"))


def publish_item_action(arguments: dict, actor: str, approved_by: str | None = None) -> dict:
    if arguments.get("jobStatus"):
        return projection_status_action(arguments)
    if arguments.get("drain") is True:
        return drain_publish_queue_action()
    client = authoring_client()
    candidate = client.get_record("Item", arguments["id"]) or {}
    if arguments.get("approvedRequestId"):   # the console carrying out a person's approval: only that very version publishes (publish_gate.require_approved_request)
        from papyrus_content.publish_gate import require_approved_request
        require_approved_request(client, str(arguments["approvedRequestId"]), candidate or {"id": arguments["id"]}, "publish")
    live = client.get_record("PublishedItem", published_item_id_for(candidate.get("lineageId") or arguments["id"]))
    render_preflight(client, arguments["id"])   # a page the site cannot render is refused before any published data is written
    from papyrus_content.spime_publication import PublicationActivity
    result = publish_item(client, arguments["id"], actor=actor, approved_by=approved_by,
                          publication_activity=PublicationActivity.for_site(client), correction=public_correction(arguments),
                          no_factual_change=arguments.get("noFactualChange") is True)
    response = {
        "ok": True,
        "changed": result.changed,
        **({"publicEventId": result.public_event_id} if result.public_event_id else {}),
        "publishedId": result.published_item_id,
        "versionNumber": result.version_number,
        **remove_schedules(client, candidate, int(candidate["versionNumber"]) if candidate.get("versionNumber") else None),   # publishing now ends the schedule
        **(count_first_publication(client, candidate, arguments["id"]) if result.changed else {}),
    }
    if result.changed and live is not None and live.get("type") and live.get("type") != candidate.get("type"):
        # The type decides the address (urls.types), so the live page moves; the old address stops working (no redirect).
        response["typeChangedFrom"] = live["type"]
    if result.changed:
        response.update(site_triggers_for(client, arguments["id"]))
    published_item_id = result.published_item_id if result.changed else None
    if arguments.get("async") is True and projection_configured():
        # The CLI asks for this (PPY-3acc8d): the data is saved now and the pages are built in the background; it asks for the job's status.
        response.update(start_projection_job(client, arguments["id"], version=result.version_number, published_item_id=published_item_id,
                                             queue_only=arguments.get("queueOnly") is True))
        return response
    response.update(project_item_action(client, arguments["id"], unpublished=False, published_item_id=published_item_id))
    return response


def remove_schedules(client, item: dict, version_number: int | None) -> dict:
    """A publish or a takedown makes a Story's schedule meaningless: remove the schedules of its versions up to ``version_number`` (all of them when None). The publish
    has already happened, so a failure here is reported and never undoes it; the schedule then finds its version published (or the Story gone) and does nothing."""
    from papyrus_content.content_item_lifecycle import is_story_item_type

    if not is_story_item_type(item.get("type")):
        return {}
    try:
        removed = schedule_service(client).clear_through(str(item.get("lineageId") or item["id"]), version_number)
    except Exception as error:  # noqa: BLE001 - reported to the caller in the answer
        return {"schedule": {"removed": [], "error": f"{type(error).__name__}: {error}"}}
    return {"schedule": {"removed": removed}} if removed else {}


def unpublish_item_action(arguments: dict, actor: str) -> dict:
    client = authoring_client()
    candidate = client.get_record("Item", arguments["id"]) or {}
    if arguments.get("approvedRequestId"):   # the console carrying out a person's approval to take this very version down
        from papyrus_content.publish_gate import require_approved_request
        require_approved_request(client, str(arguments["approvedRequestId"]), candidate or {"id": arguments["id"]}, "unpublish")
    from papyrus_content.spime_publication import PublicationActivity
    result = unpublish_item(client, arguments["id"], actor=actor, publication_activity=PublicationActivity.for_site(client))
    response = {"ok": True, "changed": result.changed}
    if candidate:
        response.update(remove_schedules(client, candidate, None))
    if result.changed:
        response.update(site_triggers_for(client, arguments["id"]))
    if arguments.get("async") is True and projection_configured():
        # As for a publish (PPY-f171b4): rewriting the listings, feeds and redirects can outlast AppSync's 30 seconds, so the data is saved now,
        # the work runs in the background, and the caller asks for the job's status until it ends.
        response.update(start_projection_job(client, arguments["id"], version=None, published_item_id=None, unpublished=True))
        return response
    response.update(project_item_action(client, arguments["id"], unpublished=True))
    return response


def caller_from_event(event: dict) -> Caller:
    identity = event.get("identity") or {}
    groups = identity.get("groups")
    return Caller(actor=actor_from_event(event), person=person_from_event(event), groups=tuple(groups or ()) if identity.get("sub") else None)


def schedule_item_action(arguments: dict, event: dict) -> dict:
    """``scheduleItem`` ``{"operation": "schedule" | "schedule_list", "arguments": {...}}``: the one operation table of scheduled publishing (story_schedule.OPERATIONS)."""
    client = authoring_client()
    try:
        service = schedule_service(client)
    except ScheduleError as error:
        return error.to_response()
    operation = str(arguments.get("operation") or "")
    caller = caller_from_event(event)
    from papyrus_content.spime_settings import spime_rollout_at
    from papyrus_content.story_provenance import editing_as
    provenance = None
    if operation == "schedule" and (spime_rollout_at(client) or arguments.get("provenance") is not None):
        from papyrus_content.story_provenance import verified_declaration
        identity = event.get("identity") or {}
        who = story_command_caller(identity, client)
        provenance = verified_declaration(arguments.get("provenance"), lane=who.lane, subject=identity.get("sub"), client=client)
        caller = Caller(actor=provenance.get("agentProduct") or who.actor, groups=caller.groups,
                        person=who.approver)   # a signed-in editor's agent schedules as that session, as the editor does (publish_gate.py)
    with editing_as(provenance):   # an agent scheduling a new version of a live Story meets the publish gate now, not when the timer fires (publish_gate.py)
        return run_schedule_operation(operation, arguments.get("arguments") or {}, service, caller)


def publish_localization_action(client, task: dict) -> dict:
    """The dispatcher's ``publish-localization`` task: publish the translation a run saved cleanly, through the ordinary publish path (``publish_item_action``).

    ``localize.publish.publishable`` decides (language enabled, the original still published at this very text, the run saved it cleanly, not live
    already). A refusal of the publish itself (the site's approval gate, an unrendered page) is recorded on the request and is not retried: retrying
    cannot change a decision a person has to make. The language's public gate is the projection's: a language that is not public gets no page."""
    from papyrus_content.editorial_checks import settings_from
    from papyrus_content.localize import desired_state
    from papyrus_content.localize.publish import publishable

    request = client.get_record("LocalizationRequest", str(task["requestId"]))
    if request is None or request.get("publish") is not True:
        return {"ok": True, "published": False, "reason": "no request asks for this translation to be published"}
    decision = publishable(client, request, settings_from(GraphQLEditorialStore(execute=client.graphql, tenant_id=getattr(client, "tenant_id", None))))
    if decision.version is None:
        return {"ok": True, "published": False, "reason": decision.reason}
    if decision.done:
        desired_state.record_outcome(client, request, state="published", run_key=request.get("runKey"))
        return {"ok": True, "published": True, "alreadyLive": True}
    try:
        result = publish_item_action({"id": decision.version["id"], "async": True}, "AI (translation on publish)")
    except PublishError as error:
        client.update_record("LocalizationRequest", {"id": request["id"], "reason": f"not published [{error.code}]: {error.message}"[:1000]})
        return {"ok": True, "published": False, "reason": error.message, "code": error.code}
    desired_state.record_outcome(client, request, state="published", run_key=request.get("runKey"))
    return {"ok": True, "published": bool(result.get("ok")), "versionId": decision.version["id"]}


def publish_scheduled_action(client, task: dict) -> dict:
    """The Scheduler's event at the scheduled moment: claim the Story's schedule once, then publish its newest version by the normal publish path (see story_schedule.py).
    ``task["itemId"]`` may be an older version than the newest: the schedule belongs to the Story. A refusal of the publish gate (an open checklist, an unrendered page)
    blocks the schedule and tells the editors what is open; any other failure fails the run so Lambda retries it and then sends it to the dead letter queue, and the
    Story stays scheduled and is shown as overdue."""
    service = schedule_service(client)

    def publish(row: dict) -> dict:
        by = str(row.get("scheduledBy") or "unknown")
        return publish_item_action({"id": row["id"], "async": True}, f"scheduled by {by}", by)

    return service.run_scheduled_publish(str(task["itemId"]), str(task["scheduledPublishAt"]), publish)


def move_story_stage_action(arguments: dict, actor: str) -> dict:
    from papyrus_content.story_reporting import move_story_stage

    client = authoring_client()
    try:
        result = move_story_stage(client, arguments["lineageId"], arguments["stage"], actor=actor, reason=arguments.get("reason"))
    except ValueError as error:
        return {"ok": False, "errors": [{"code": "invalid-stage", "message": str(error), "line": None}]}
    return {"ok": True, **result}


def suggest_reference_links_action(arguments: dict) -> dict:
    """Suggests related References and concepts for one Reference from the site's vector index and files them as suggested links.
    The Reference's stored summary vector is the query, so no embedding is computed and no OpenAI key is needed."""
    from papyrus_knowledge_query.services import S3VectorsProvider

    from papyrus_content.reference_suggestions import suggest_for

    reference_id = str(arguments.get("referenceId") or "").strip()
    if not reference_id:
        raise PublishError("invalid-input", "referenceId is required.")
    index_arn = (os.environ.get("PAPYRUS_S3_VECTOR_INDEX_ARN") or "").strip()
    if not index_arn:
        return {"ok": False, "errors": [{"code": "knowledge-index-not-configured", "message": "Suggestions need the knowledge index.", "line": None}]}
    client = authoring_client()
    provider = S3VectorsProvider(vector_index_arn=index_arn, region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    try:
        return {"ok": True, **suggest_for(client, provider, reference_id)}
    except ValueError as error:
        return {"ok": False, "errors": [{"code": "suggestion-rejected", "message": str(error), "line": None}]}


def reference_neighbours_action(arguments: dict) -> dict:
    """What the site's vector index says about a Reference's neighbours (src/papyrus_content/reference_neighbours.py). Two kinds:

    * ``section``: the Sections the nearest editor-filed References are in (``referenceId``: a record or lineage id), for the section agent and the Section proof.
    * ``vote``: the neighbourhood of a Reference a person is voting on (``lineageId``, ``corpusId``), which the vote records.

    The function holds the index and its grants, so no other caller needs either. Without the index the answer says so; it is never an empty result."""
    from papyrus_knowledge_query.services import S3VectorsProvider

    from papyrus_content.reference_neighbours import section_neighbours, vote_neighbour_numbers
    from papyrus_content.story_reporting import current_reference

    index_arn = (os.environ.get("PAPYRUS_S3_VECTOR_INDEX_ARN") or "").strip()
    if not index_arn:
        return {"ok": False, "errors": [{"code": "knowledge-index-not-configured", "message": "Neighbours need the knowledge index.", "line": None}]}
    provider = S3VectorsProvider(vector_index_arn=index_arn, region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
    kind = str(arguments.get("kind") or "").strip()
    if kind == "vote":
        lineage_id = str(arguments.get("lineageId") or "").strip()
        if not lineage_id:
            raise PublishError("invalid-input", "lineageId is required.")
        return {"ok": True, "numbers": vote_neighbour_numbers(provider, lineage_id=lineage_id, corpus_id=str(arguments.get("corpusId") or "").strip() or None)}
    if kind == "section":
        reference_id = str(arguments.get("referenceId") or "").strip()
        if not reference_id:
            raise PublishError("invalid-input", "referenceId is required.")
        client = authoring_client()
        reference = current_reference(client, reference_id)
        if reference is None:
            return {"ok": False, "errors": [{"code": "reference-not-found", "message": f"Reference {reference_id} was not found.", "line": None}]}
        return {"ok": True, "evidence": section_neighbours(client, provider, reference)}
    raise PublishError("invalid-input", "kind must be section or vote.")


def request_staging_build_action() -> dict:
    cms_app_id = (os.environ.get("PAPYRUS_CMS_AMPLIFY_APP_ID") or "").strip()
    if not cms_app_id:
        return {"ok": False, "errors": [{"code": "staging-build-not-configured", "message": "This site has no staging build configured.", "line": None}]}
    staging_branch = (os.environ.get("PAPYRUS_STAGING_BRANCH") or "").strip() or DEFAULT_STAGING_BRANCH
    build = trigger_staging_build(cms_app_id=cms_app_id, staging_branch=staging_branch)
    return {"ok": True, "build": build}


def add_story_agent_note_action(arguments: dict, person: str | None) -> dict:
    """An AI agent's note on a Story, saved as a ModelAttachment owned by the Story (``story_agent_notes``), never as a Message.
    The backend stamps who ran the agent from the signed-in identity; the agent's name is only a label. Callers are editors and admins (the schema's groups)."""
    from papyrus_content.story_agent_notes import save_agent_note
    from papyrus_content.story_provenance import declaration

    if not person:
        return {"ok": False, "errors": [{"code": "not-signed-in", "message": "Sign in as an editor to add an agent note.", "line": None}]}
    client = authoring_client()
    try:
        version = arguments.get("versionNumber")
        result = save_agent_note(
            client, arguments["lineageId"], agent=arguments.get("agent"), body=arguments.get("body"), summary=arguments.get("summary") or None,
            reference_lineage_id=arguments.get("referenceLineageId") or None, version_number=int(version) if version not in (None, "") else None,
            by_sub=person, by_kind="user",
            provenance=declaration(arguments["provenance"], agent_only=True) if arguments.get("provenance") is not None else None,
        )
    except (KeyError, ValueError) as error:
        return {"ok": False, "errors": [{"code": "agent-note-rejected", "message": str(error), "line": None}]}
    return {"ok": True, **result}


def create_story_from_reference_action(arguments: dict, actor: str) -> dict:
    """One tap in the newsroom: a draft story started from a Reference (``story_from_reference.create_story_from_reference``). Never changes the Reference's status."""
    from papyrus_content.ideas.signal_queue import ReferenceSummaries
    from papyrus_content.story_from_reference import create_story_from_reference

    client = authoring_client()
    summaries = ReferenceSummaries(client)
    try:
        result = create_story_from_reference(
            client, arguments["referenceId"], actor=actor, item_type=arguments.get("itemType") or None, again=bool(arguments.get("again")), variation=arguments.get("variation") or None, summary_of=summaries.read,
        )
    except ValueError as error:   # includes StoryAlreadyBasedOnSource, whose message names the Story that holds the source
        return {"ok": False, "errors": [{"code": "story-not-created", "message": str(error), "line": None}]}
    return {"ok": True, **result}


def refuse_identity_pool_caller(identity: dict) -> None:
    """An IAM call made with a signed-in account's own identity pool role is not an operator's: only an editor's session or an IAM role of the account may ask."""
    if any(identity.get(key) for key in ("cognitoIdentityId", "cognitoIdentityPoolId", "cognitoIdentityAuthType")):
        raise PermissionError("An editor, or an operator on one of the account's own IAM roles, is required.")


def _require_agent_staff(identity: dict) -> None:
    from papyrus_content.staff_groups import has_editor_rights
    issuer = os.environ.get("PAPYRUS_USER_POOL_ISSUER")
    claims = identity.get("claims") or {}
    if not issuer or identity.get("issuer") != issuer or not identity.get("sub") or not has_editor_rights(claims.get("cognito:groups")):
        raise PermissionError("A verified editor is required.")


def agent_request_story_publish_action(arguments: dict, identity: dict, *, client=None, dynamodb=None) -> dict:
    from papyrus_content.mcp_publish_request import request_publish
    _require_agent_staff(identity)
    if os.environ.get("PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED") != "true":
        raise ValueError("Publish requests are unavailable on this site.")
    lineage, expected = arguments.get("lineageId"), arguments.get("expectedCurrentVersionId")
    if not all(isinstance(value, str) and value.strip() for value in (lineage, expected)):
        raise ValueError("A Story and its expected current version are required.")
    if client is None: client, _ = create_authoring_client()
    if dynamodb is None:
        import boto3
        dynamodb = boto3.client("dynamodb")
    from papyrus_content.story_provenance import editing_as, verified_declaration

    who = story_command_caller(identity, client)
    actor = verified_declaration(arguments.get("provenance"), lane=who.lane, subject=identity["sub"], client=client)
    def publish() -> dict:   # a site that needs no approval, or a request a person approved: this call is the publish (the one ``stories publish`` runs)
        from papyrus_content.story_operations import Caller, run_story_operation

        return run_story_operation("publish", {"lineageId": lineage, "expectedCurrentVersionId": expected}, client, Caller(who.actor, who.person, who.lane), story_command_services(client))

    with editing_as(actor):
        return request_publish(client, dynamodb, os.environ.get("PAPYRUS_ITEM_TABLE", ""), os.environ.get("PAPYRUS_REVIEW_REQUEST_TABLE", ""),
                               lineage=lineage, expected=expected, actor=who.actor, single_publication=current_tenant_context().single_publication, publish=publish)


def _stale_story_message(client, lineage: str, expected: str, found: dict | None) -> str:
    """What an agent needs to recover from a refused save: the version it expected, the Story's working version now, and the command that reads it again."""
    from papyrus_content.story_reporting import current_story_version

    try:
        actual = current_story_version(client, lineage)["id"]
    except Exception:
        actual = None
    why = "that version belongs to another Story" if found and found.get("lineageId") != lineage else "no such version" if not found else f"that version is {found.get('versionState') or 'not the working version'}"
    now = f"the Story's current version is {actual}" if actual else "the Story's current version could not be read"
    return (f"stale_version: Expected {expected} to be the Story's current version, but {now} ({why}). "
            f"Run `papyrus stories show {lineage}` to read it again, then retry with --version-id {actual or 'the id it shows'}.")


def agent_save_story_draft_action(arguments: dict, identity: dict, *, client=None, dynamodb=None) -> dict:
    """One signed-in editor's agent saves one immutable, conditionally-current draft."""
    from papyrus_content.mcp_story_transaction import persist_agent_story_version
    _require_agent_staff(identity)
    expected = arguments.get("expectedCurrentVersionId")
    lineage = arguments.get("lineageId")
    body = arguments.get("body")
    reason = arguments.get("reason")
    front = arguments.get("frontMatter")
    if not all(isinstance(value, str) and value.strip() for value in (expected, lineage, body, reason)) or (front is not None and not isinstance(front, str)):
        raise ValueError("A Story, current version, body, and reason are required.")
    if client is None:
        client, _ = create_authoring_client()
    current = client.get_record("Item", expected)
    # A Story created and never saved has only its first version, written as "draft"; that row is its working record until the first save (the transaction below accepts both).
    if not current or current.get("lineageId") != lineage or current.get("versionState") not in ("current", "draft") or not current.get("updatedAt"):
        raise ValueError(_stale_story_message(client, lineage, expected, current))
    if front is None:
        metadata = current.get("metadata") or {}
        if isinstance(metadata, str): metadata = json.loads(metadata)
        front = metadata.get("frontMatterYaml")
    if dynamodb is None:
        import boto3
        dynamodb = boto3.client("dynamodb")
    def persist(lineage_id, current_id, record):
        persist_agent_story_version(client, os.environ.get("PAPYRUS_ITEM_TABLE", ""), dynamodb, lineage_id, current_id, current["updatedAt"], record,
                                    activity_table=os.environ.get("PAPYRUS_STORY_ACTIVITY_TABLE", ""), media_table=os.environ.get("PAPYRUS_MEDIA_ASSET_TABLE", ""))
    from papyrus_content.story_provenance import editing_as, verified_declaration
    who = story_command_caller(identity, client)
    actor = verified_declaration(arguments.get("provenance"), lane=who.lane, subject=identity["sub"], client=client)
    with editing_as(actor):
        record = save_story_version(client, lineage, front_matter_yaml=front, body_markus=body, actor="AI" if actor["actorKind"] == "agent" else who.draft_actor, change_reason=reason,
                                expected_current_id=expected, atomic_persist=persist, rewrite=arguments.get("rewrite") is True)
    outlined = None
    if arguments.get("outline") is True:   # the saved version is the Story's outline (the draft step counts the versions after it); a failure here is told, never hidden
        from papyrus_content.story_reporting import mark_story_outline

        try:
            outlined = mark_story_outline(client, record, actor=who.actor)
        except Exception as error:   # noqa: BLE001 - the version is saved; say that the marker was not
            outlined = {"error": f"The version is saved, but it could not be marked as the outline: {str(error)[:200]}"}
    # A successful transaction must always be reported as saved even if the subsequent check fails.
    try:
        from papyrus_content.editorial_commands import check_saved_version_best_effort
        check = check_saved_version_best_effort(record["id"])
    except Exception:
        check = {"itemId": record["id"], "notChecked": "Editorial check unavailable; run a check on this saved version."}
    from papyrus_content.tweet_snapshot import saved_post_warnings

    warnings = saved_post_warnings(record)
    scheduled_note = schedule_save_note(client, record)   # a scheduled Story hears now, not at the time, that this version would not publish
    return {"ok": True, "item": {"id": record["id"], "lineageId": lineage, "versionNumber": record["versionNumber"]}, "editorialCheck": check, **({"warnings": warnings} if warnings else {}),
            **({"outline": outlined} if outlined is not None else {}), **({"scheduleNote": scheduled_note} if scheduled_note else {})}


# --- stories group (PPY-617c64, PPY-802c06) ------------------------------------------------------------------------------------------------------
class StoryCommandCaller:
    """Who is behind a ``storyCommand`` or ``agentSaveStoryDraft`` call, decided from the token's sign-in client (``curation_caller``), never from the request."""

    def __init__(self, lane: str, actor: str, person: str | None, draft_actor: str):
        self.lane, self.actor, self.person, self.draft_actor = lane, actor, person, draft_actor

    @property
    def approver(self) -> str | None:
        """Who approves a publish this caller makes (``story_operations.signed_in_approver``): the person, or the name a signed-in CLI or MCP session records."""
        from papyrus_content.story_operations import Caller, signed_in_approver

        return signed_in_approver(Caller(self.actor, self.person, self.lane))


def story_command_caller(identity: dict, client=None) -> StoryCommandCaller:
    """The lane, the name versions and ratings record, the signed-in person, and the label of a saved draft: ``agent:<sub>`` and ``AI`` for an MCP session,
    ``<profile name> via cli`` for a CLI session, the person otherwise. Only a Newsroom session carries a person who may approve a publish."""
    from papyrus_content.curation_caller import classify_caller
    from papyrus_content.signed_in_person import profile_display_name

    caller = classify_caller(identity, os.environ)
    sub = str(identity.get("sub") or caller.sub or "")
    named = actor_from_event({"identity": identity})
    if caller.lane == "mcp-session":
        return StoryCommandCaller(caller.lane, f"agent:{sub}", None, "AI")
    if caller.lane == "cli-session":
        label = ((profile_display_name(client, sub) if client is not None else None) or named) + " via cli"
        return StoryCommandCaller(caller.lane, label, None, label)
    return StoryCommandCaller(caller.lane, named, sub or None if caller.lane == "newsroom-session" else None, "AI")


if TYPE_CHECKING:
    from papyrus_content.story_operations import Services


def story_command_services(client) -> "Services":
    import boto3
    from papyrus_content.projection.draft_preview import preview_link, render_saved_version
    from papyrus_content.projection.runtime import PUBLIC_URL_ENV, load_projector
    from papyrus_content.story_operations import Services
    from papyrus_content.tenancy import is_shared_stack

    def rerender(authoring, lineages: list[str]) -> list[dict]:
        """One answer per Story: the refusal or the scheduled job (its ``jobKey``), so the command can say plainly what it knows."""
        return [refresh_site_pages_action({"operation": "site_rerender_pages", "scope": "story", "storyLineageId": lineage, "invalidate": False, "async": True}, "story-command")
                for lineage in lineages]

    return Services(
        publish=publish_item_action, unpublish=unpublish_item_action, project=lambda c, item_id: project_item_action(c, item_id, unpublished=True),
        schedule=schedule_service, projector=lambda c: load_projector(os.environ), dynamodb=boto3.client("dynamodb"), item_table=os.environ.get("PAPYRUS_ITEM_TABLE", ""),
        activity_table=os.environ.get("PAPYRUS_STORY_ACTIVITY_TABLE", ""), media_table=os.environ.get("PAPYRUS_MEDIA_ASSET_TABLE", ""),
        suppression_refresh=lambda lineage: refresh_service(client).rerender("story", lineage=lineage, confirm=True),
        invalidation_complete=lambda distribution, request: boto3.client("cloudfront").get_invalidation(
            DistributionId=distribution, Id=request)["Invalidation"]["Status"] == "Completed",
        media_bucket=(os.environ.get("PAPYRUS_MEDIA_BUCKET_NAME") or "").strip() or None, s3=boto3.client("s3"), rerender=rerender,
        preview=lambda authoring, row: render_saved_version(authoring, row, os.environ),   # the draft preview: reads the site, writes nothing, takes no lease
        pending_preview=lambda authoring, row: render_saved_version(authoring, row, os.environ, bounded=True),
        preview_link=lambda authoring, row: preview_link(authoring, row, os.environ),
        pending_preview_origin=None if is_shared_stack() else os.environ.get(PUBLIC_URL_ENV),
        tenant_id=current_tenant_context().tenant_id,
    )


def story_command_action(arguments: dict, event: dict, *, client=None, services=None) -> dict:
    """``storyCommand`` ``{"operation": name, "arguments": {...}}``: one operation of the Stories table (``story_operations.OPERATIONS``) as the signed-in editor.
    The editor's token cannot reach S3, the Scheduler or the append-only relation updates, so the work runs here with this function's own rights."""
    from papyrus_content.story_operations import Caller, run_story_operation

    identity = event.get("identity") or {}
    _require_agent_staff(identity)
    client = client or authoring_client()
    who = story_command_caller(identity, client)
    from papyrus_content.story_operations import OPERATIONS
    from papyrus_content.story_provenance import editing_as, verified_declaration

    name = str(arguments.get("operation") or "")
    operation = OPERATIONS.get(name)
    provenance = None
    if operation and operation.writes:
        provenance = verified_declaration(arguments.get("provenance"), lane=who.lane, subject=identity["sub"], client=client)
    label = provenance["agentProduct"] if (provenance or {}).get("actorKind") == "agent" and who.lane != "mcp-session" else who.actor
    with editing_as(provenance):
        return run_story_operation(name, arguments.get("arguments") or {}, client, Caller(label, who.person if (provenance or {}).get("actorKind") == "person" else None, who.lane),
                                   services or story_command_services(client))
# --- end stories group ----------------------------------------------------------------------------------------------------------------------


SWEEP_TASKS = frozenset({"all", "deploy-render", DEPLOY_RENDER_TASK, PAGE_REFRESH_RERENDER_TASK, SEARCH_DOCUMENT_BUILD_TASK})   # whole-site renders: their reads are a named sweep, never over budget


def metered_caller(event: dict) -> tuple[str, bool]:
    """The request meter's name for one invocation (``lambda:content-actions:<field or task>``), and whether it is a whole-site sweep."""
    if PROJECTION_TASK_KEY in event:
        name = str((event.get(PROJECTION_TASK_KEY) or {}).get("task") or "task")
        return f"lambda:content-actions:{name}", name in SWEEP_TASKS
    if "referenceNeighbours" in event:
        return "lambda:content-actions:referenceNeighbours", False
    if "refreshSitePages" in event:
        return "lambda:content-actions:refreshSitePages", False
    return f"lambda:content-actions:{event.get('fieldName') or 'unknown'}", False


def _own_account_id() -> str | None:
    return (INVOKED_FUNCTION_ARN or "").split(":")[4] if INVOKED_FUNCTION_ARN and INVOKED_FUNCTION_ARN.count(":") >= 4 else None


def issue_story_save_action(arguments, identity):
    """The atomic write of an issue Story's next version, asked by the shared procedure runner (which holds no site table) with its IAM role. Only an IAM principal of this function's own
    account may ask (``announcements.actions.is_operator_of_this_account``); a stale version is answered as ``{"ok": false, "error": "stale_version"}``."""
    from papyrus_content.announcements.actions import is_operator_of_this_account
    from papyrus_content.announcements.issue_story_door import save

    account = (INVOKED_FUNCTION_ARN or "").split(":")[4] if INVOKED_FUNCTION_ARN and INVOKED_FUNCTION_ARN.count(":") >= 4 else None
    if not is_operator_of_this_account(identity, account):
        raise PermissionError("Only the site's own procedure runner writes an issue Story through this field.")
    try:
        save(authoring_client(), arguments["lineage"], arguments["expected"], arguments["record"], arguments["expectedUpdatedAt"])
    except ValueError as stale:
        if str(stale).startswith("stale_version"):
            return {"ok": False, "error": "stale_version", "message": str(stale)}
        raise
    return {"ok": True}


def agent_gated_write_action(arguments, identity, *, client=None, read_policy=None):
    """The site's gated write door (``agent_gate/door.py``): one record write of an agent's run, checked against the site's live agent policy by the one gate and made with this function's rights, or
    answered with the gate's refusal. Only an IAM principal of this function's own account may ask (the shared procedure runner), and the tenant is the one the call's context names."""
    from papyrus_content.agent_gate import door
    from papyrus_content.announcements.actions import is_operator_of_this_account

    account = (INVOKED_FUNCTION_ARN or "").split(":")[4] if INVOKED_FUNCTION_ARN and INVOKED_FUNCTION_ARN.count(":") >= 4 else None
    if not is_operator_of_this_account(identity, account):
        raise PermissionError("Only the site's own procedure runner writes through the gated write door.")
    client = client or authoring_client()
    if read_policy is None:
        def read_policy():
            import boto3
            from papyrus_content.agent_policy import AgentPolicyStore
            from papyrus_content.agent_policy.run_gate import SiteCatalogue
            from papyrus_content.site_store import SiteStore

            bucket = (os.environ.get("PAPYRUS_MEDIA_BUCKET_NAME") or "").strip()
            if not bucket:
                raise RuntimeError("The function has no site bucket named, so it cannot read the agent policy.")
            return AgentPolicyStore(SiteStore(boto3.client("s3"), bucket, SiteCatalogue(client))).read(current_tenant_context().tenant_id)
    return door.serve(client, arguments, read_policy=read_policy)


def handler(event, context=None):
    """One metered run per invocation: its AppSync requests are counted and summarised in one ``papyrus_request_summary`` log line (docs/request-meter.md)."""
    global INVOKED_FUNCTION_ARN, INVOCATION_ENDS_AT
    INVOKED_FUNCTION_ARN = getattr(context, "invoked_function_arn", None)
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    INVOCATION_ENDS_AT = time.time() + remaining() / 1000.0 if callable(remaining) else None
    caller, sweep = metered_caller(event)
    with request_meter.run(caller, emit="log", sweep=sweep):
        return _handle(event, context)


def _handle(event, context=None):
    if "Records" in event:
        from papyrus_content.spime_publication_feed import process_publication_stream
        return process_publication_stream(event["Records"], client_for=authoring_client,
                                          schedule=schedule_projection_task, projects=projection_configured, previews=draft_previews_on)
    if PROJECTION_TASK_KEY in event:   # a task the platform invoked: on a shared stack it names its tenant, like any IAM-signed call
        task = event[PROJECTION_TASK_KEY]
        if task.get("task") == FRESHNESS_TASK:   # the scheduled freshness check reads only the lock table
            from papyrus_content.tenancy import is_shared_stack

            if is_shared_stack():   # no tenant is named, so it must never drain as one: it measures, and says so loudly when it would have asked for a drain
                return run_freshness_check(may_schedule=False)
            with acting_for(build_invocation_tenant_context(None)):   # a dedicated stack acts for its one tenant, as every other task does
                return run_freshness_check()
        with acting_for(build_invocation_tenant_context(task.get("tenantId"))):
            return run_projection_task(task, context)
    if "referenceNeighbours" in event:   # asked by the vote's own function (category-action), which signs no GraphQL call: the neighbourhood the vote records
        request = event["referenceNeighbours"]
        with acting_for(build_invocation_tenant_context(request.get("tenantId"))):
            return reference_neighbours_action({key: value for key, value in request.items() if key != "tenantId"})
    if "refreshSitePages" in event:   # a direct invocation by an operator's profile: the operator lane needs no CloudFront rights of its own
        request = event["refreshSitePages"]
        with acting_for(build_invocation_tenant_context(request.get("tenantId"))):
            return refresh_site_pages_action({key: value for key, value in request.items() if key != "tenantId"}, str(event.get("who") or "operator"))
    with acting_for(build_event_tenant_context(event)):   # one context per call, from the event's identity; a shared stack refuses before any read
        return _handle_field(event)


def _handle_field(event):
    field = event["fieldName"]
    if field == "storyActivityPage":
        from papyrus_content.spime_query import story_activity_page
        from papyrus_content.staff_groups import has_editor_rights

        from papyrus_content.announcements.actions import is_operator_of_this_account

        identity = event.get("identity") or {}
        tenant = current_tenant_context()
        # The platform operator's IAM profile (``papyrus --auth iam system pages project``) reads the history the Lambda's projection reads; any other caller is a verified editor.
        if not is_operator_of_this_account(identity, _own_account_id()):
            _require_agent_staff(identity)
            if tenant.mode == "shared" and not has_editor_rights(tenant.roles):
                raise PermissionError("An editor of this publication is required.")
        args = event["arguments"]
        return story_activity_page(tenant.tenant_id, args["lineageId"], limit=args.get("limit"), cursor=args.get("cursor"))
    if field == "newsroomHold":
        from papyrus_content.newsroom_hold_aws import read_hold_answer
        return read_hold_answer(os.environ.get("PAPYRUS_ITEM_TABLE_ARN", ""))
    arguments = {key: value for key, value in parse_input(event["arguments"]["input"]).items() if key != "tenantId"}   # the tenant is never taken from the body (an IAM caller's is in the context)
    actor = actor_from_event(event)
    try:
        if field == "intakePendingReferences":
            client = authoring_client()
            try:
                created = intake_references(client, arguments, event.get("identity") or {}, defer_preview=True)   # no page is read in this request (PPY-6e7950)
                from papyrus_content.reference_prediction_queue import queue_after_intake
                return {**created, "prediction": queue_after_intake(created, arguments),   # one Cyclotron prediction per new Reference, requested once, here
                        "preview": schedule_reference_previews(created)}   # and one asynchronous preview per new Reference, whether or not the site has cloud predictions
            except IntakeError as error:
                return {"ok": False, "errors": [{"code": "intake-rejected", "message": str(error)}]}
        if field == "intakeEmailSubmissionReferences":
            client = authoring_client()
            try:
                from papyrus_content.monitoring_view import default_email_store_factory
                receipt_store = default_email_store_factory(os.environ)()
                return intake_email_submission_references(
                    client, arguments, event.get("identity") or {}, receipt_store=receipt_store)
            except IntakeError as error:
                return {"ok": False, "errors": [{"code": "intake-rejected", "message": str(error)}]}
        if field == "correctReferenceCapture":
            from papyrus_content.reference_curation_store import CurationError, correct_reference_capture

            client = authoring_client()
            try:
                return correct_reference_capture(client, arguments, event.get("identity") or {})
            except CurationError as error:
                return {"ok": False, "errors": [{"code": "correction-rejected", "message": str(error)}]}
        if field == "issueStorySave":   # the runner's write of an issue Story (announcements/issue_story_door.py): an operator of this account only
            return issue_story_save_action(arguments, event.get("identity") or {})
        if field == "agentGatedWrite":   # an agent run's record write: the gate is asked here, on the site, before the write is made (agent_gate/door.py)
            return agent_gated_write_action(arguments, event.get("identity") or {})
        if field == "deriveMarkus":
            return derive_markus_action(arguments)
        if field == "storyCommand":
            return story_command_action(arguments, event)
        if field == "agentRequestStoryPublish":
            return agent_request_story_publish_action(arguments, event.get("identity") or {})
        if field == "agentSaveStoryDraft":
            return agent_save_story_draft_action(arguments, event.get("identity") or {})
        if field in {"saveItemDraft", "publishItem", "unpublishItem", "createStoryFromReference", "moveStoryStage"}:
            if field == "publishItem" and (arguments.get("jobStatus") or arguments.get("drain")):
                return publish_item_action(arguments, actor)
            from papyrus_content.spime_settings import spime_rollout_at
            from papyrus_content.story_provenance import editing_as, verified_declaration
            client = authoring_client()
            approver = person_from_event(event)
            provenance = None
            if spime_rollout_at(client):
                identity = event.get("identity") or {}
                who = story_command_caller(identity, client)
                provenance = verified_declaration(arguments.get("provenance"), lane=who.lane, subject=identity.get("sub"), client=client)
                approver = who.approver   # an agent in an editor's sign-in approves as that session does
                if provenance["actorKind"] == "agent":
                    actor = provenance["agentProduct"]
            with editing_as(provenance):
                if field == "createStoryFromReference":
                    return create_story_from_reference_action(arguments, actor)
                if field == "moveStoryStage":
                    return move_story_stage_action(arguments, actor)
                if field == "saveItemDraft":
                    return save_item_draft_action(arguments, actor, approver)
                if field == "publishItem":
                    return publish_item_action(arguments, actor, approver)
                return unpublish_item_action(arguments, actor)
        if field == "setStoryStep":
            return set_story_step_action(arguments, event)
        if field == "copyEditFlags":
            return copy_edit_flags_action(arguments, event)
        if field == "dismissFinding":
            return dismiss_finding_action(arguments, event)
        if field == "addStoryAgentNote":
            return add_story_agent_note_action(arguments, person_from_event(event))
        if field == "scheduleItem":
            return schedule_item_action(arguments, event)
        if field == "suggestReferenceLinks":
            return suggest_reference_links_action(arguments)
        if field == "referenceNeighbours":
            refuse_identity_pool_caller(event.get("identity") or {})
            return reference_neighbours_action(arguments)
        if field == "refreshSitePages":
            return refresh_site_pages_action(arguments, actor)
        if field == "requestStagingBuild":
            return request_staging_build_action()
        if field == RECORDS_DOOR_FIELD:   # a plugin's Lambda cannot be granted the Announcement and Delivery models, so it asks this function, which is (announcements/records_door.py)
            return handle_records_door(authoring_client(), arguments)
    except PublishError as error:
        return failure_response(error)
    raise ValueError(f"Unsupported field {field}")
