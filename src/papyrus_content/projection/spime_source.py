"""Build a public spime from a tenant-scoped newsroom client."""
import json
import os

from ..spime_query import TABLE_ENV, story_activity_page
from .spimes import build_public_spime, published_spime_version

PAGE_QUERY = """
query StoryActivityPage($lineage: ID!, $cursor: String, $tenant: String) {
  storyActivityPage(lineageId: $lineage, cursor: $cursor, tenantId: $tenant)
}
"""


def _events(client, tenant, lineage):
    cursor = None
    while True:
        if os.environ.get(TABLE_ENV):
            page = story_activity_page(tenant, lineage, cursor=cursor)
        else:
            data = client.graphql(PAGE_QUERY, {"lineage": lineage, "cursor": cursor, "tenant": tenant})
            value = data["storyActivityPage"]
            page = json.loads(value) if isinstance(value, str) else value
        yield from page["items"]
        cursor = page["cursor"]
        if cursor is None:
            return


def load_public_spime(source, client, summary, *, rollout, mode="published"):
    if not summary.lineage_id or not summary.published_at or mode == "off" or (mode == "published" and not rollout):
        return None
    live = source.published_row(summary.item_id)
    tenant = client.tenant_id
    if (not live or live.get("itemLineageId") != summary.lineage_id or live.get("tenantId") != tenant
            or live.get("sourceItemId") != summary.item_id):
        return None

    from ..spime_snapshots import load_snapshot
    lineage = summary.lineage_id
    development = None
    if mode == "full":
        # The exact live version is the root of the disclosed chain. Later drafts and branches remain private.
        from ..story_reporting import story_versions
        from ..spime_media import development_images

        versions = story_versions(client, lineage)
        development = {row["id"]: row for row in versions
                       if row.get("tenantId") == tenant and row.get("lineageId") == lineage}

    def authored_version(row):
        return published_spime_version({**row, "versionNumber": None}, media=development_images(client, row))

    return build_public_spime(summary, _events(client, tenant, summary.lineage_id), rollout_at=rollout,
                              current_public_version=live.get("versionNumber"), development=development,
                              load_development=authored_version, live_version_published_at=live.get("versionPublishedAt"),
                              load_snapshot=lambda version, digest: load_snapshot(tenant, summary.lineage_id, version, digest))
