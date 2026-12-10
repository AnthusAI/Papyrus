"""The post-deploy render: project every published page, then look for drift without repairing it."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field, replace

from .engine import ProjectionContext, ReconcileReport, project_all, project_site_shell, reconcile, remove_superseded_pages
from .model import ProjectionReport

METRIC_NAMESPACE = "Papyrus/Projection"
DRIFT_METRIC_NAME = "DeployRenderDrift"
LISTED_KEYS_LIMIT = 25


@dataclass
class DeployRenderReport:
    render: ProjectionReport
    drift: ReconcileReport
    superseded_removed: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.render.ok and self.drift.ok

    @property
    def drift_count(self) -> int:
        """Pages the site store is behind on. A Story that could not be rendered is counted whether or not its older page is
        stale, so the drift alarm names the deploy that left a Story out."""
        return (
            len(self.render.unrenderable)
            + len(self.drift.stale_items)
            + len(self.drift.removed_items)
            + len(self.drift.stale_listings)
            + len(self.drift.orphan_pages)
        )

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "written": len(self.render.written),
            "deleted": len(self.render.deleted) + len(self.superseded_removed),
            "supersededRemoved": len(self.superseded_removed),
            "errors": [*self.render.errors, *self.drift.errors],
            "unrenderable": self.render.unrenderable[:LISTED_KEYS_LIMIT],
            "drift": {
                "found": self.drift.drift,
                "count": self.drift_count,
                "staleItems": self.drift.stale_items[:LISTED_KEYS_LIMIT],
                "removedItems": self.drift.removed_items[:LISTED_KEYS_LIMIT],
                "staleListings": self.drift.stale_listings[:LISTED_KEYS_LIMIT],
                "orphanPages": self.drift.orphan_pages[:LISTED_KEYS_LIMIT],
                "orphanGroups": orphan_groups(self.drift.orphan_pages),
            },
        }


def orphan_groups(keys: list[str]) -> dict[str, int]:
    """How many orphan pages sit under each directory (two levels, ``es/reference-lists``): the list of keys is cut at ``LISTED_KEYS_LIMIT``, this is not."""
    counts: dict[str, int] = {}
    for key in keys:
        group = "/".join(key.split("/")[:2]) if key.count("/") >= 2 else key.rpartition("/")[0] or key
        counts[group] = counts.get(group, 0) + 1
    return dict(sorted(counts.items()))


def deploy_render(context: ProjectionContext) -> DeployRenderReport:
    """Render everything, then run reconcile as a dry run: orphans and other drift are reported, never deleted, except the orphan pages the projector
    proves nothing renders any more (the pages an edition wrote before its path segments were translated, once their replacement is in place,
    and the files of Reference list chunks that a list no longer has, in every language edition).

    A Story whose own content cannot be rendered does not fail the render: it is reported (``unrenderable``, and in the drift
    count the alarm watches) and the others are rendered. A failure of the platform (storage, the projector) still raises."""
    render = project_all(replace(context, tolerate_unrenderable=True))
    drift = reconcile(context, dry_run=True)
    removed = remove_superseded_pages(context, drift)
    return DeployRenderReport(render=render, drift=drift, superseded_removed=removed)


def deploy_render_shell(context: ProjectionContext) -> DeployRenderReport:
    """The deploy render of the page-building function: the static files and the listing pages, then the same drift check as ``deploy_render``.

    Rendering every item page as well took longer than the function may run on a large site (Machines on Machines, 2026-12-10: the render was
    stopped at 900 seconds with nothing written and the lease held), so the function asks for the item-pages pass instead, which the build queue
    does in parts. ``deploy_render`` (everything in one run) stays for a command-line run, which has no such limit."""
    render = project_site_shell(replace(context, tolerate_unrenderable=True))
    drift = reconcile(context, dry_run=True)
    removed = remove_superseded_pages(context, drift)
    return DeployRenderReport(render=render, drift=drift, superseded_removed=removed)


def skipped_metric_line(reason: str) -> str:
    """The metric line of a render that did not run because another projection holds the site's lease. It counts as one drift, so the alarm that watches the drift
    count names the deploy that left the site's pages as they were; the deploy itself is not failed, because the render only refreshes pages (the site's data is
    already deployed) and the projection that holds the lease is writing the same site."""
    return json.dumps(
        {
            "_aws": {
                "Timestamp": int(time.time() * 1000),
                "CloudWatchMetrics": [
                    {"Namespace": METRIC_NAMESPACE, "Dimensions": [["FunctionName"]], "Metrics": [{"Name": DRIFT_METRIC_NAME, "Unit": "Count"}]}
                ],
            },
            "FunctionName": os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "unknown"),
            DRIFT_METRIC_NAME: 1,
            "deployRender": {"ok": True, "skipped": reason},
        }
    )


def drift_metric_line(report: DeployRenderReport) -> str:
    """A CloudWatch embedded-metric-format log line: it becomes the metric the drift alarm watches."""
    return json.dumps(
        {
            "_aws": {
                "Timestamp": int(time.time() * 1000),
                "CloudWatchMetrics": [
                    {"Namespace": METRIC_NAMESPACE, "Dimensions": [["FunctionName"]], "Metrics": [{"Name": DRIFT_METRIC_NAME, "Unit": "Count"}]}
                ],
            },
            "FunctionName": os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "unknown"),
            DRIFT_METRIC_NAME: report.drift_count,
            "deployRender": report.to_dict(),
        }
    )
