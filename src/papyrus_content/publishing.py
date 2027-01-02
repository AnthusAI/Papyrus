"""Save, publish and unpublish Items and their Published* projection (PPY-b3a10e).

One module used by the CLI now and by the editor Lambda later. An ``Item`` is
edited in place; each publish increments the published counter kept on the single
``PublishedItem`` row of the lineage. Publishing never touches an ``Item`` record's own
``versionNumber`` (its place in the lineage's draft history).
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from .authors import author_names
from .machine_writes import apply_stamp
from .markus_renderer.derive import BodyError, derive_body
from .projection.stored import PROJECTION_METADATA_KEY, projection_metadata
from .publish_gate import LIVE_CHANGE_KEY, PUBLISH_APPROVAL_KEY, PUBLISH_RECORD_FOR_EDITORS_KEY, public_approval, public_live_change, record_for_editors
from .published_reviewer import REVIEWED_BY_KEY, public_reviewer_name, reviewed_by_for_publish
from .record_helpers import compact_dict, content_hash_for, slugify, to_aws_json
from .content_item_lifecycle import UNTYPED_ITEM_TYPE, head_stage_fields, is_story_item_type
from .item_stars import assert_no_item_stars
from .item_front_matter import dek_from_front_matter
from .item_language import ItemLanguageMissing, item_language, item_language_group
from .story_types import stories_addressed_by_id
from .public_id_claims import LEGACY_PATHS_KEY, PublicIdTaken, claim_for_publish, claim_new_story
from .story_public_id import PUBLIC_ID_KEY, PublicIdError
from .wiki_stamp import WIKI_PAGE_ITEM_TYPE, stamp_problems

PUBLISHED_ID_PREFIX = "published-"
#: The key a projection task carries when its item was just published (``{"publishedItemId": ...}``): the page is made, and then the Story's follow-up work (its translations)
#: is asked for. Nothing in a publish tells another function: a Story's page going live reaches the announce agent from the Item change feed.
PUBLISHED_TASK_KEY = "published"
DATE_FORMATS = ("%A, %B %d, %Y", "%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%Y/%m/%d")
MEDIA_COMMON_FIELDS = (
    "type role sortKey storagePath externalUrl alt caption credit width height aspectRatio focalX focalY "
    "minHeight preferredHeight maxHeight crop wrapsText metadata"
).split()


@dataclass
class ItemFields:
    type: str
    slug: str
    section: str | None
    front_matter_yaml: str | None
    body_markus: str
    aliases: list[str]
    id: str | None = None
    source_path: str | None = None
    overrides: dict | None = None
    #: ``{"runId", "writer"}`` of a machine write: recorded in ``metadata.machineWrite`` (machine_writes.py).
    machine_write: dict | None = None
    #: Keys merged into the Item's ``metadata`` as the row is written (``pod`` from ``papyrus pods load``); a key given here replaces the stored one.
    metadata: dict | None = None


@dataclass
class PublishResult:
    changed: bool
    item_id: str
    published_item_id: str
    version_number: int | None
    deleted_media_ids: list[str] = field(default_factory=list)
    public_event_id: str | None = None
    #: Required checklist steps that were closed by a skip, each ``{key, label, reason}``: the publish answer shows that they were skipped and why.
    skipped_steps: list[dict[str, str]] = field(default_factory=list)


LOGGER = logging.getLogger(__name__)


class PublishError(Exception):
    def __init__(self, code: str, message: str = "", errors: list[BodyError] | None = None, details: dict[str, Any] | None = None):
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.errors = list(errors or [])
        self.details = dict(details or {})   # machine-readable extras, e.g. {"openSteps": [{"key", "label"}]} for checklist-open


def item_id_for(section: str | None, slug: str) -> str:
    section_slug = slugify(section or "")
    return f"item-{section_slug}-{slug}" if section_slug else f"item-{slug}"


def new_item_id() -> str:
    return "item-" + uuid.uuid4().hex[:12]


def published_item_id_for(lineage_id: str) -> str:
    return PUBLISHED_ID_PREFIX + lineage_id


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_from_date_value(value: Any) -> str | None:
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%dT00:00:00Z")
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
    if parsed is not None:
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        if "T" not in text and " " not in text:
            return parsed.strftime("%Y-%m-%dT00:00:00Z")
        return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(text, date_format).strftime("%Y-%m-%dT00:00:00Z")
        except ValueError:
            continue
    return None


def _first_text(*values: Any) -> str | None:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def columns_from_front_matter(fm: dict) -> dict:
    title = _first_text(fm.get("title"))
    names = author_names(fm.get("authors") if fm.get("authors") else fm.get("author"))
    byline = ", ".join(names) if names else None
    return {
        "title": title,
        "headline": title,
        "sortTitle": title,
        "deck": dek_from_front_matter(fm),   # the one derivation: item_front_matter.DEK_KEYS
        "byline": byline,
        "publishedAt": _iso_from_date_value(fm.get("date")),
    }


def _load_front_matter(front_matter_yaml: str | None) -> dict:
    if not front_matter_yaml or not front_matter_yaml.strip():
        return {}
    import yaml

    loaded = yaml.safe_load(front_matter_yaml)
    return loaded if isinstance(loaded, dict) else {}


def _parse_json_object(value: Any) -> dict:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def with_tweet_snapshots(front_matter_yaml: str | None, body_markus: str, previous_front_matter_yaml: str | None = None, *, refresh: set[str] | None = None,
                         language: str | None = None) -> str | None:
    """The front matter with the snapshots of the body's embedded X posts (``::tweet``): the ones it holds, the previous version's, or a fresh fetch. Every save path calls it."""
    if "::tweet{" not in (body_markus or "") and "tweets:" not in (front_matter_yaml or ""):
        return front_matter_yaml
    from .tweet_rehost import site_rehoster
    from . import tweet_snapshot
    from .tweet_connected_account import connected_account_fetcher

    result = tweet_snapshot.ensure_tweet_snapshots(front_matter_yaml, body_markus, previous_front_matter_yaml=previous_front_matter_yaml, refresh=refresh, rehost=site_rehoster(),
                                                   fetch=tweet_snapshot.keyless_first(tweet_snapshot.fetch_syndication, connected_account_fetcher()))
    for post_id, message in result.warnings:
        LOGGER.warning("tweet-snapshot (%s): %s", post_id, message)
    if not language:
        return result.front_matter_yaml
    from .tweet_translation import translate_snapshots_in_front_matter

    translated = translate_snapshots_in_front_matter(result.front_matter_yaml, language)
    for post_id, message in translated.warnings:
        LOGGER.warning("tweet-translation (%s): %s", post_id, message)
    return translated.front_matter_yaml


def story_language_for_translation(client, existing: dict | None) -> str | None:
    """The language the Story is written in (its saved version's, else the site's primary), or ``None`` when it cannot be read: a save never fails over it."""
    try:
        from .editorial_checks import GraphQLEditorialStore, settings_from
        from .editorial_languages import primary_language

        if existing and existing.get("language"):
            return str(existing["language"])
        return primary_language(settings_from(GraphQLEditorialStore(execute=client.graphql, tenant_id=getattr(client, "tenant_id", None))))
    except Exception:
        return None


def link_embedded_references(client, record: dict, body_markus: str, *, actor: str) -> list[dict]:
    """After a save: link the Story to the Reference of each embedded X post that has one (``tweet_reference_links``). Never raises."""
    if "::tweet{" not in (body_markus or ""):
        return []
    from .tweet_reference_links import link_embedded_references as link
    from .tweet_snapshot import embedded_posts

    return link(client, record, embedded_posts(body_markus), actor=actor)


def _derive_or_raise(front_matter_yaml: str | None, body_markus: str) -> dict:
    derivation = derive_body(front_matter_yaml, body_markus)
    if not derivation.ok:
        first = derivation.errors[0]
        raise PublishError(first.code, first.message, list(derivation.errors))
    for warning in derivation.warnings:
        LOGGER.warning("%s (line %s): %s", warning.code, warning.line, warning.message)
    return derivation.body_ir


def _status_keys(item_type: str, section: str | None, status: str) -> dict[str, str]:
    return {
        "typeStatus": f"{item_type}#{status}",
        "sectionStatus": f"{slugify(section or '')}#{status}",
    }


def _source_content_hash(fields: ItemFields) -> str:
    return content_hash_for(
        {
            "type": fields.type,
            "slug": fields.slug,
            "section": fields.section,
            "frontMatterYaml": fields.front_matter_yaml,
            "bodyMarkus": fields.body_markus,
            "aliases": list(fields.aliases),
        }
    )


def _without_server_fields(record: dict) -> dict:
    return {key: value for key, value in record.items() if key not in ("createdAt", "updatedAt")}


def save_item(
    client,
    fields: ItemFields,
    *,
    actor: str,
    now: str | None = None,
    expected_content_hash: str | None = None,
    allow_published_slug_change: bool = False,
) -> dict:
    now = now or utc_now_iso()
    item_id = fields.id or new_item_id()
    existing = client.get_record("Item", item_id)
    fields.front_matter_yaml = with_tweet_snapshots(
        fields.front_matter_yaml, fields.body_markus, _parse_json_object((existing or {}).get("metadata")).get("frontMatterYaml"),
        language=story_language_for_translation(client, existing) if "::tweet{" in (fields.body_markus or "") else None,
    )
    envelope = _derive_or_raise(fields.front_matter_yaml, fields.body_markus)
    columns = columns_from_front_matter(_load_front_matter(fields.front_matter_yaml))

    if existing is not None:
        if expected_content_hash is not None and expected_content_hash != existing.get("contentHash"):
            raise PublishError("conflict", "The item changed since it was loaded.")
        if existing.get("slug") != fields.slug:
            lineage_id = existing.get("lineageId") or item_id
            was_published = (
                existing.get("status") == "published"
                or client.get_record("PublishedItem", published_item_id_for(lineage_id)) is not None
            )
            if was_published and not allow_published_slug_change and not stories_addressed_by_id():   # on an id-addressed site the slug is decoration after the id, so it is never locked
                raise PublishError("slug-locked", "The slug cannot change once the item has been published.")
        base = _without_server_fields(existing)
        status = existing.get("status") or "draft"
        columns["publishedAt"] = existing.get("publishedAt")
        metadata = _parse_json_object(existing.get("metadata"))
        if fields.source_path is None:
            fields.source_path = (metadata.get("source") or {}).get("path")
    else:
        base = {
            "id": item_id,
            "lineageId": item_id,
            "versionNumber": 1,
            "versionState": "current",
            "versionCreatedAt": now,
            "versionCreatedBy": actor,
            "changeReason": "created",
            "stage": "reporting",
        }
        status = "draft"
        metadata = {}

    columns.update({key: value for key, value in (fields.overrides or {}).items()})
    metadata["frontMatterYaml"] = fields.front_matter_yaml
    metadata["source"] = {"path": fields.source_path}
    metadata.update(fields.metadata or {})
    apply_stamp(metadata, fields.machine_write, created=existing is None, now=now)
    if existing is None and is_story_item_type(fields.type):
        claim_new_story_for_save(client, {**base, **compact_dict(columns)}, metadata, now)

    record = {
        **base,
        **compact_dict(columns),
        "type": fields.type,
        "slug": fields.slug,
        "section": fields.section,
        "status": status,
        **_status_keys(fields.type, fields.section, status),
        "bodyMarkus": fields.body_markus,
        "bodyIr": to_aws_json(envelope),
        "aliases": list(fields.aliases),
        "metadata": to_aws_json(metadata),
        "contentHash": _source_content_hash(fields),
    }
    record.update(head_stage_fields(record))   # a save in place keeps the row in the head stage index while it is the head
    payload = compact_dict(record)
    if existing is None or existing.get("contentHash") != record["contentHash"]:
        from .story_provenance import current_provenance, version_authorship
        if current_provenance() is not None:
            payload.update(version_authorship())
        elif existing is not None:
            # An unattributed in-place edit must clear the previous writer. The stream identifies its own operation.
            payload.update(provenance=None, operationId=None)
    client.upsert("Item", payload)
    link_embedded_references(client, {**record, **payload}, fields.body_markus, actor=actor)
    return {**record, **payload}


def _media_src_paths(media: list[dict]) -> set[str]:
    return {
        str(_parse_json_object(row.get("metadata")).get("srcPath"))
        for row in media
        if _parse_json_object(row.get("metadata")).get("srcPath")
    }


def _require_images_present(envelope: dict, media: list[dict]) -> None:
    available = _media_src_paths(media)
    for image in envelope["papyrus"]["images"].values():
        src = image.get("src") or ""
        if src.startswith(("http://", "https://")):
            continue
        if src not in available:
            raise PublishError("image-missing", src)


def _require_agent_pictures_reviewed(media: list[dict]) -> None:
    """A picture an agent applied on a site whose image guidelines say ``before_publish`` holds the Story until a person looks at it (PPY-579260). The setting was recorded on
    the picture's row when it was applied; ``after_the_fact`` sites, and pictures a person applied, are never held."""
    for row in media:
        metadata = _parse_json_object(row.get("metadata"))
        if metadata.get("appliedByKind") == "agent" and metadata.get("reviewStatus") == "unreviewed" and metadata.get("imageReview") == "before_publish":
            raise PublishError("picture-unreviewed", f"The picture {metadata.get('srcPath')} was added by an agent and this site reviews pictures before publishing: a person looks at it and applies it again with --reviewed.")


def project_item_to_published(
    item: dict,
    media: list[dict],
    *,
    published_at: str,
    version_published_at: str,
    version_published_by: str,
    version_number: int,
    reviewed_by: dict | None = None,
    legacy_paths: dict[str, str] | None = None,
    publish_approval: dict | None = None,
    live_change: dict | None = None,
) -> tuple[dict, list[dict]]:
    lineage_id = item.get("lineageId") or item["id"]
    published_id = published_item_id_for(lineage_id)
    section = item.get("section")
    metadata = _parse_json_object(item.get("metadata"))
    # A board move carries private reasons, signed-in subjects and delegated actor details.
    from .story_reporting import STAGE_MOVES_KEY
    metadata.pop(STAGE_MOVES_KEY, None)
    metadata["sourceContentHash"] = item.get("contentHash")
    # The person who reviewed this version (published_reviewer.py), or nothing: never carried over from an Item's own metadata.
    metadata.pop(REVIEWED_BY_KEY, None)
    if reviewed_by:
        metadata[REVIEWED_BY_KEY] = reviewed_by
    # Who approved and who stated the kind of change are for signed-in editors (the Story's own row); the published record says only what anyone may read.
    metadata.pop(PUBLISH_RECORD_FOR_EDITORS_KEY, None)
    metadata.pop(PUBLISH_APPROVAL_KEY, None)
    if publish_approval:
        metadata[PUBLISH_APPROVAL_KEY] = public_approval(publish_approval, at=version_published_at)
    metadata.pop(LIVE_CHANGE_KEY, None)
    if live_change:
        metadata[LIVE_CHANGE_KEY] = public_live_change(live_change)
    # The Story's frozen pre-switch page keys, from its claim (public_id_claims.LEGACY_PATHS_KEY): never carried over from an Item's own metadata, so only a
    # Story published before its site switched to id addresses keeps a page at its old slug-only address.
    metadata.pop(LEGACY_PATHS_KEY, None)
    if legacy_paths:
        metadata[LEGACY_PATHS_KEY] = dict(legacy_paths)
    metadata[PROJECTION_METADATA_KEY] = projection_metadata(metadata.get("frontMatterYaml"), item.get("bodyMarkus"))
    published = {
        "id": published_id,
        "sourceItemId": item["id"],
        "itemLineageId": lineage_id,
        "versionNumber": version_number,
        "type": item.get("type"),
        "status": "published",
        **_status_keys(item.get("type") or "", section, "published"),
        "slug": item.get("slug"),
        "shortSlug": item.get("shortSlug"),
        "section": section,
        "title": item.get("title"),
        "headline": item.get("headline"),
        "deck": item.get("deck"),
        "bodyMarkus": item.get("bodyMarkus"),
        "bodyIr": item.get("bodyIr"),
        "aliases": list(item.get("aliases") or []),
        "metadata": to_aws_json(metadata),
        "byline": item.get("byline"),
        "dateline": item.get("dateline"),
        "publishedAt": published_at,
        "versionPublishedAt": version_published_at,
        "versionPublishedBy": public_reviewer_name(version_published_by),   # the published record names its publisher by the same label rule as its reviewer; the Story's own row keeps the label as recorded
        "sortTitle": item.get("sortTitle"),
        "pullQuotes": [],
        "layout": to_aws_json({"source": "cms"}),
        "editorial": to_aws_json({}),
        # The language of the published version and its group, copied from the version (item_language.py): the projection serves each language under
        # its URL prefix and joins the group's published languages (docs/multilingual-serving.md). A version without a language is refused, naming the backfill.
        "language": item_language(item),
        "languageGroupId": item_language_group(item),
    }
    published_media = [
        compact_dict(
            {
                "id": published_item_id_for(row["id"]),
                "sourceMediaAssetId": row["id"],
                "publishedItemId": published_id,
                "sourceItemId": item["id"],
                "itemLineageId": lineage_id,
                **{name: row.get(name) for name in MEDIA_COMMON_FIELDS},
            }
        )
        for row in media
    ]
    assert_no_item_stars(published)   # stars are private: they order the newsroom and never reach a published row
    return compact_dict(published), published_media


def _load_item(client, item_id: str) -> dict:
    item = client.get_record("Item", item_id)
    if item is None:
        raise PublishError("not-found", f"No item {item_id}")
    return item


def _delete_published_media(client, lineage_id: str, rows: list[dict]) -> list[str]:
    """Delete the published picture rows of a lineage that its projection no longer keeps; the ids it actually deleted. See ``delete_lineage_row``
    for why a row with no tenant stamp is still the lineage's to delete and a row that is already gone is not a failure."""
    return [row["id"] for row in rows if client.delete_lineage_row("PublishedMediaAsset", row["id"], lineage_id)]


def claim_new_story_for_save(client, row: dict, metadata: dict, now: str) -> None:
    """A Story being created claims its public id before its first row is written (``public_id_claims.claim_new_story``); a computed id that another
    Story already holds is replaced by a fresh one, pinned in ``metadata``. A pinned id that is malformed or taken refuses the save, and nothing is written."""
    try:
        pinned = claim_new_story(client, row, metadata, now=now)
    except PublicIdError as error:
        raise PublishError("public-id-invalid", str(error)) from error
    except PublicIdTaken as error:
        raise PublishError("public-id-taken", str(error)) from error
    if pinned:
        metadata[PUBLIC_ID_KEY] = pinned


def claim_public_id_for_publish(client, item: dict, metadata: dict, previous_published: dict | None, now: str) -> dict[str, str]:
    """The Story takes its public id (``metadata.publicId`` when pinned, else the one its language group computes) as a claim row, and gives up the id its last
    publication held when it changed. A pinned id that is malformed, or that another published Story already holds, refuses the publish."""
    try:
        return claim_for_publish(client, item, metadata, previous_published, now=now).legacy_paths
    except PublicIdError as error:
        raise PublishError("public-id-invalid", str(error)) from error
    except PublicIdTaken as error:
        raise PublishError("public-id-taken", str(error)) from error


def publish_item(
    client, item_id: str, *, actor: str, now: str | None = None, approved_by: str | None = None,
    publication_activity=None, correction: dict | None = None, without_editorial_checklist: bool = False, no_factual_change: bool = False,
) -> PublishResult:
    """Publish an item. ``approved_by`` names the signed-in person whose action this is (the console editor); a site that requires
    approval (see ``publish_gate``) refuses every publish that has neither that nor an approved review request for this version.
    The checklist of the lineage being published gates it, a translation's included (``story_checklist.require_checklist_closed``).
    ``without_editorial_checklist`` is for a page no editor writes, such as a newsletter issue's landing page that the assembler makes from Stories already public: it has no research or review to do."""
    now = now or utc_now_iso()
    item = _load_item(client, item_id)
    lineage_id = item.get("lineageId") or item_id
    published_id = published_item_id_for(lineage_id)
    metadata = _parse_json_object(item.get("metadata"))
    envelope = _derive_or_raise(metadata.get("frontMatterYaml"), item.get("bodyMarkus") or "")
    if item.get("type") == "sub-task":
        raise PublishError("sub-task-not-publishable", "A checklist step belongs to its Story and is never published on its own.")
    if item.get("type") == UNTYPED_ITEM_TYPE:
        raise PublishError("type-required", "This story has no type yet. Choose its type, then publish: the site decides where a page lives from it.")
    if item.get("type") == WIKI_PAGE_ITEM_TYPE:
        problems = stamp_problems(_load_front_matter(metadata.get("frontMatterYaml")))
        if problems:
            raise PublishError("wiki-stamp", "A wiki page needs a review stamp to be published: " + "; ".join(problems))
    try:
        item_language(item), item_language_group(item)
    except ItemLanguageMissing as error:
        raise PublishError("language-missing", str(error)) from error
    media = client.list_by_index("mediaAssetsByItemAndSortKey", item_id)
    _require_images_present(envelope, media)
    _require_agent_pictures_reviewed(media)

    existing = client.get_record("PublishedItem", published_id)
    existing_metadata = _parse_json_object((existing or {}).get("metadata"))
    already_projected = (existing is not None and existing.get("sourceItemId") == item_id
                         and existing_metadata.get("sourceContentHash") == item.get("contentHash"))
    reviewed_by = reviewed_by_for_publish(client, item)
    # A review recorded after the version went live is carried by publishing it again: the same version, with its reviewer.
    unchanged_publication = already_projected and existing_metadata.get(REVIEWED_BY_KEY) == reviewed_by
    if correction and publication_activity is None:
        raise PublishError("history-disabled", "Enable story history before publishing a dated correction.")
    public_event_id = None
    if correction:
        if already_projected:
            public_event_id = publication_activity.existing_correction(client, lineage_id, item_id, correction)
            if public_event_id is None:
                raise PublishError("correction-needs-revision", "Save a revised version to correct the current publication.")
        elif not existing or existing.get("sourceItemId") == item_id:
            raise PublishError("correction-needs-revision", "A correction publishes a new version of an earlier public version.")
    if unchanged_publication and item.get("status") == "published":
        claim_public_id_for_publish(client, item, metadata, existing, now)   # the words are live already; a changed pinned id still moves the claim
        return PublishResult(False, item_id, published_id, existing.get("versionNumber"), public_event_id=public_event_id)
    from .localization_publish import original_of, require_publishable
    from .publish_gate import ensure_publish_approval, live_change_record
    from .story_checklist import ChecklistError, require_checklist_closed

    original = original_of(client, item)
    if original is not None:
        require_publishable(client, item, original)   # a translation is published only while its original is, and a hold on it is cleared (localization_publish.py)
    # The note on a change to live words is an editor's statement about a Story: a translation follows its original, and a wiki page or a page no editor writes has no such statement to make.
    is_an_editors_story = original is None and item.get("type") != WIKI_PAGE_ITEM_TYPE and not without_editorial_checklist
    change_of_live_words = live_change_record(
        client, replaces_a_live_version=existing is not None and not already_projected, has_public_correction=bool(correction),
        no_factual_change=no_factual_change, declared_by=approved_by or actor) if is_an_editors_story else None
    if approved_by:   # a person's approval is the one touchpoint: their review and the stars they confirm are recorded before the checklist is read (publish_touchpoint.py)
        from .publish_touchpoint import settle

        settle(client, item, person=approved_by)
    skipped_steps: list[dict[str, str]] = []
    try:
        skipped_steps = [] if without_editorial_checklist else require_checklist_closed(client, item) or []   # the checklist of this lineage (a Story's or a language's): every required step done, or skipped / not applicable with a reason
    except ChecklistError as error:
        raise PublishError("checklist-open", str(error), details={"openSteps": error.open_steps}) from error
    approval_of_this_publish = ensure_publish_approval(client, item, approved_by=approved_by, actor=actor)
    legacy_paths = claim_public_id_for_publish(client, item, metadata, existing, now)   # the first write of a publish: after every check and the gate
    if item.get("type") == WIKI_PAGE_ITEM_TYPE:
        # A concept's own page is served in every language the site serves, so the concept's name is needed in each (a note in the work list; nothing is named now).
        from .entity_labels.wanted import record_wanted_for_page

        record_wanted_for_page(client, str(_load_front_matter(metadata.get("frontMatterYaml")).get("entityKey") or ""), now=now)
    if original is not None:
        # The pages of this language show the concepts the original is tagged with, so their names are needed here. Only a note in the work list: nothing is named now.
        from .entity_labels.wanted import record_wanted_for_translation

        record_wanted_for_translation(client, original, item_language(item), now=now)
    if already_projected:
        version_number = existing.get("versionNumber") or 1
    elif existing is not None:
        version_number = (existing.get("versionNumber") or 0) + 1
    else:
        version_number = 1

    projectable = {**item, "bodyIr": to_aws_json(envelope)}
    published, published_media = project_item_to_published(
        projectable,
        media,
        published_at=item.get("publishedAt") or now,   # the first publication: save_story_version carries it to every later version
        version_published_at=now,
        version_published_by=actor,
        version_number=version_number,
        reviewed_by=reviewed_by,
        legacy_paths=legacy_paths,
        publish_approval=approval_of_this_publish if isinstance(approval_of_this_publish, dict) else None,
        live_change=change_of_live_words,
    )

    from .spime_media import retain_publication_media
    retain_publication_media(client, projectable, media, existing, now)

    for row in published_media:
        client.upsert("PublishedMediaAsset", row)
    keep_ids = {row["id"] for row in published_media}
    deleted = _delete_published_media(
        client, lineage_id, [row for row in client.list_by_index("publishedMediaAssetsByItemAndSortKey", published_id) if row["id"] not in keep_ids]
    )
    if unchanged_publication:
        # The public transaction succeeded but the Item status update may have failed on a previous attempt.
        now = existing.get("versionPublishedAt") or now
    elif publication_activity is None:
        client.upsert("PublishedItem", published)
    else:
        public_event_id = publication_activity.commit(client, existing, published, at=now, correction=correction,
                                                     approved_label=(reviewed_by or {}).get("name"))
    # Read again: a step of this publish (the approver's review and stars) may have written the Story's metadata since it was loaded.
    metadata_as_stored_now = _parse_json_object((client.get_record("Item", item_id) or item).get("metadata"))
    client.update_record(
        "Item",
        {
            "id": item_id,
            "status": "published",
            "stage": "published",
            **_status_keys(item.get("type") or "", item.get("section"), "published"),
            "publishedAt": published["publishedAt"],
            "versionPublishedAt": now,
            "versionPublishedBy": actor,
            "versionState": "current",
            "bodyIr": to_aws_json(envelope),
            "metadata": to_aws_json({**metadata_as_stored_now, PUBLISH_RECORD_FOR_EDITORS_KEY: record_for_editors(
                approval_of_this_publish if isinstance(approval_of_this_publish, dict) else None, change_of_live_words, version_number=int(item["versionNumber"]) if item.get("versionNumber") is not None else None, at=now, published_by=actor)}),
            **head_stage_fields({"versionState": "current", "stage": "published"}),   # the published record is the head
        },
    )
    # The published record is the one current record of its lineage, and the only one in the head stage index.
    from .story_reporting import superseding_update

    for sibling in client.list_by_index("itemsByLineageAndVersion", lineage_id):
        if sibling["id"] != item_id and sibling.get("versionState") in ("current", "draft"):
            client.update_record("Item", superseding_update(sibling))
    from .content_item_lifecycle import is_story_item_type

    if is_story_item_type(item.get("type")):
        from .story_checklist import mark_published

        mark_published(client, lineage_id, actor_label=actor)
    if not isinstance(client, DryRunClient):
        # The one place every publish ends in, so no path (the console's, the command line's, a schedule's, an import's) can publish without it.
        from .localize.auto import request_after_publish

        request_after_publish(client, item_id)
    return PublishResult(True, item_id, published_id, version_number, deleted, public_event_id, skipped_steps)


def unpublish_item(client, item_id: str, *, actor: str, now: str | None = None, publication_activity=None) -> PublishResult:
    now = now or utc_now_iso()
    item = _load_item(client, item_id)
    lineage_id = item.get("lineageId") or item_id
    published_id = published_item_id_for(lineage_id)
    published = client.get_record("PublishedItem", published_id)
    media_rows = client.list_by_index("publishedMediaAssetsByItemAndSortKey", published_id)
    if published is None and not media_rows and item.get("status") != "published":
        return PublishResult(False, item_id, published_id, (published or {}).get("versionNumber"))
    deleted = _delete_published_media(client, lineage_id, media_rows)
    if published is not None:
        if publication_activity is None:
            client.delete_record("PublishedItem", published_id)
        else:
            publication_activity.commit(client, published, None, at=now)
    client.update_record(
        "Item",
        {
            "id": item_id,
            "status": "draft",
            "stage": "review",
            **_status_keys(item.get("type") or "", item.get("section"), "draft"),
            **head_stage_fields({**item, "stage": "review"}),
        },
    )
    return PublishResult(True, item_id, published_id, (published or {}).get("versionNumber"), deleted)


class DryRunClient:
    """Passes reads through and records writes without performing them."""

    def __init__(self, client) -> None:
        self._client = client
        self.planned: list[dict[str, str]] = []

    @property
    def tenant_id(self) -> str | None:
        """The wrapped client's tenant: a read made through a dry run is checked against the same scope as the real publish."""
        return getattr(self._client, "tenant_id", None)

    def get_record(self, model_name: str, record_id: str):
        return self._client.get_record(model_name, record_id)

    def list_by_index(self, index_name: str, key_value: str, **kwargs):
        return self._client.list_by_index(index_name, key_value, **kwargs)

    def upsert(self, model_name: str, payload: dict) -> str:
        self.planned.append({"operation": "upsert", "model": model_name, "id": payload["id"]})
        return "planned"

    def create_record(self, model_name: str, payload: dict) -> None:
        self.planned.append({"operation": "create", "model": model_name, "id": payload["id"]})

    def create_record_if_absent(self, model_name: str, payload: dict) -> bool:
        if self._client.get_record(model_name, payload["id"]) is not None:
            return False
        self.planned.append({"operation": "create", "model": model_name, "id": payload["id"]})
        return True

    def list_records(self, model_name: str):
        return self._client.list_records(model_name)

    def update_record(self, model_name: str, payload: dict) -> None:
        self.planned.append({"operation": "update", "model": model_name, "id": payload["id"]})

    def delete_record(self, model_name: str, record_id: str) -> None:
        self.planned.append({"operation": "delete", "model": model_name, "id": record_id})

    def delete_lineage_row(self, model_name: str, record_id: str, lineage_id: str) -> bool:
        self.planned.append({"operation": "delete", "model": model_name, "id": record_id})
        return True

    #: Reads a publish makes beyond the ones above, passed through as they are. A download slot is a read: it names a file to fetch and changes nothing. Any other
    #: method, a write among them, is not passed through, so a dry run never performs a write it does not know about.
    READ_METHOD_PREFIXES = ("get_", "list_", "iterate_", "graphql_read")
    READ_METHODS = ("create_model_attachment_download", "download_attachment")

    def __getattr__(self, name: str):
        if name.startswith(self.READ_METHOD_PREFIXES) or name in self.READ_METHODS:
            return getattr(self._client, name)
        raise AttributeError(f"A dry run of a publish does not pass {name} through: it is not a read.")
