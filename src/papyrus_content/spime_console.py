"""Save a console edit as an immutable version while keeping live edits live."""
from __future__ import annotations

import json
import os

from .publishing import ItemFields, PublishError, _source_content_hash
from .story_types import stories_addressed_by_id
from .story_reporting import _carry_media_forward, current_story_version, save_story_version, story_versions


def save_console_revision(client, existing, fields: ItemFields, *, actor, reason, expected_hash, separate):
    import boto3
    from .mcp_story_transaction import persist_agent_story_version

    if expected_hash is not None and expected_hash != existing.get("contentHash"):
        raise PublishError("conflict", "The item changed since it was loaded.")
    lineage = existing.get("lineageId") or existing["id"]
    target_hash = _source_content_hash(fields)
    latest = current_story_version(client, lineage)
    if latest["id"] != existing["id"]:
        if latest.get("previousVersionId") != existing["id"] or latest.get("contentHash") != target_hash:
            raise PublishError("conflict", "The working version changed since this story was opened.")
        from .spime_publication_feed import verified_version_actor
        from .story_provenance import current_provenance
        previous_actor = verified_version_actor(client, boto3.client("dynamodb"), os.environ["PAPYRUS_STORY_ACTIVITY_TABLE"], lineage, latest["id"])
        if not previous_actor or previous_actor != current_provenance():
            raise PublishError("conflict", "Another editor saved the working version. Reload the story before editing it.")
        # The transaction may already have committed. Finish copying its media before allowing republication.
        envelope = latest["bodyIr"]
        _carry_media_forward(client, latest["id"], json.loads(envelope) if isinstance(envelope, str) else envelope,
                             fields.front_matter_yaml, story_versions(client, lineage))
        return latest
    if latest.get("contentHash") == target_hash and not separate:
        return latest
    if not separate and existing.get("versionPublishedAt") and fields.slug != existing.get("slug") and not stories_addressed_by_id():   # on an id-addressed site the slug is decoration after the id
        raise PublishError("slug-locked", "The slug cannot change once the item has been published.")
    def persist(lineage, previous, following):
        persist_agent_story_version(client, os.environ["PAPYRUS_ITEM_TABLE"], boto3.client("dynamodb"), lineage, previous,
                                    existing["updatedAt"], following, activity_table=os.environ["PAPYRUS_STORY_ACTIVITY_TABLE"],
                                    media_table=os.environ.get("PAPYRUS_MEDIA_ASSET_TABLE", ""))
    return save_story_version(client, lineage, front_matter_yaml=fields.front_matter_yaml, body_markus=fields.body_markus,
                              actor=actor, change_reason=reason, item_type=fields.type, overrides={"section": fields.section,
                              "slug": fields.slug, "aliases": fields.aliases}, expected_current_id=existing["id"], atomic_persist=persist)
