"""Build a public spime from a tenant-scoped newsroom client."""
import json
import os

from ..spime_query import TABLE_ENV, story_activity_page
from .spimes import build_public_spime, published_spime_version

PAGE_QUERY = """
query StoryActivityPage($lineage: ID!, $cursor: String) {
  storyActivityPage(lineageId: $lineage, cursor: $cursor)
}
"""


def _events(client, tenant, lineage):
    cursor = None
    while True:
        if os.environ.get(TABLE_ENV):
            page = story_activity_page(tenant, lineage, cursor=cursor)
        else:
            data = client.graphql(PAGE_QUERY, {"lineage": lineage, "cursor": cursor})
            value = data["storyActivityPage"]
            page = json.loads(value) if isinstance(value, str) else value
        yield from page["items"]
        cursor = page["cursor"]
        if cursor is None:
            return


def load_public_spime(source, client, summary, *, rollout):
    if not summary.lineage_id or not summary.published_at or not rollout:
        return None
    live = source.published_row(summary.item_id)
    tenant = client.tenant_id
    if not live or live.get("itemLineageId") != summary.lineage_id or live.get("tenantId") != tenant:
        return None

    def load_version(version_id):
        row = client.get_record("Item", version_id)
        if (not row or row.get("tenantId") != tenant or row.get("lineageId") != summary.lineage_id
                or not row.get("versionPublishedAt")):
            return None
        from ..spime_media import retained_images
        return published_spime_version(row, media=retained_images(row))

    from ..spime_snapshots import load_snapshot
    return build_public_spime(summary, _events(client, tenant, summary.lineage_id), rollout_at=rollout, load_version=load_version,
                              load_snapshot=lambda version, digest: load_snapshot(tenant, summary.lineage_id, version, digest))
