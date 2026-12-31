"""The structure that ties reporting work to a story (an Item lineage).

A story keeps four kinds of reporting records, all addressed by its lineage id and none needing a new table:

* Draft versions: one ``Item`` row per version, ``<lineage>-v<n>``. The row whose ``versionState`` is ``current`` is the
  working record (saving a draft or publishing a version makes that row current); the published record is the one the
  lineage's ``PublishedItem`` points at. Neither is chosen by the highest ``versionNumber``.
* References: one ``SemanticRelation`` with predicate ``uses_evidence`` per story and reference, linked by lineage ids so it
  survives new versions of either side. Its metadata ``role`` says whether the story is ``based_on`` the reference (the
  reference it was made from, written by every path that makes a story from a reference), whether the reference was
  ``consulted`` during reporting, or is ``cited`` in the article. ``based_on`` is never downgraded by a later link.
* Messages: one ``MessageThread`` of kind ``story_reporting`` per story, anchored at the lineage, holding ordered
  ``Message`` rows with author, time and kind.
* Assignments: ``Assignment.itemLineageId`` (unchanged).

See docs/story-reporting.md for the agent workflow.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from .story_provenance import media_change
from .content_item_lifecycle import CONTENT_ITEM_STAGES, REVIEW_STAGE, head_stage_fields, require_content_item_stage
from .machine_writes import apply_stamp
from .ids import hash_short, safe_id
from .item_language import translation_original
from .item_stars import carry_item_stars
from .publishing import (
    ItemFields,
    _derive_or_raise,
    _load_front_matter,
    _source_content_hash,
    _status_keys,
    _without_server_fields,
    columns_from_front_matter,
    published_item_id_for,
    utc_now_iso,
)
from .record_helpers import compact_dict, to_aws_json
from .story_schedule import SCHEDULE_FIELDS
from .story_types import require_story_type

STORY_THREAD_KIND = "story_reporting"
STORY_MESSAGE_KINDS = ("note", "research_packet", "reporting_context_packet", "draft_note", "editor_note")
STORY_REFERENCE_PREDICATE = "uses_evidence"
BASED_ON = "based_on"
SEE_ALSO_ROLE = "see_also"
#: The labels the guides name. A role is an optional label, not a closed set: any short label is stored (``normalize_role``).
STORY_REFERENCE_ROLES = ("consulted", "cited", BASED_ON, SEE_ALSO_ROLE)
MAXIMUM_ROLE_LENGTH = 60
STORY_REFERENCE_RELATION_FIELDS = {
    "relationTypeId": "semantic-relation-type-uses-evidence",
    "relationTypeKey": STORY_REFERENCE_PREDICATE,
    "relationDomain": "evidence",
}


def normalize_role(role: Any) -> str | None:
    """The stored form of a role label: lower case, words joined by ``_`` (``See also`` and ``see-also`` are ``see_also``). ``None`` for no role. A label is letters, digits
    and ``_``, at most ``MAXIMUM_ROLE_LENGTH`` characters; anything else is refused. The route that changes a role (``story-reference-role.ts``) applies the same rule."""
    text = re.sub(r"[\s\-]+", "_", str(role or "").strip().lower()).strip("_")
    if not text:
        return None
    if len(text) > MAXIMUM_ROLE_LENGTH or not re.fullmatch(r"[a-z0-9_]+", text):
        raise ValueError(f"A role is a short label of letters and digits (at most {MAXIMUM_ROLE_LENGTH} characters), such as {', '.join(STORY_REFERENCE_ROLES)}.")
    return text


def story_thread_id(lineage_id: str) -> str:
    return f"thread-story-{safe_id(lineage_id)}-{hash_short([lineage_id])[:8]}"


def story_anchor_key(lineage_id: str) -> str:
    return f"item#{lineage_id}"


def story_versions(client, lineage_id: str) -> list[dict[str, Any]]:
    """Every saved version of the story, newest first."""
    rows = client.list_by_index("itemsByLineageAndVersion", lineage_id)
    return sorted(rows, key=lambda row: int(row.get("versionNumber") or 0), reverse=True)


def working_rows(versions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The version rows a Story can be read and changed through: the one marked ``current``. A Story that was created and never saved has only its first version,
    which ``create_story`` writes as ``draft``; that row is the working record until the first save makes a ``current`` one (the editor and ``current_story_version``
    treat it the same way). A published Story's versions are all ``current`` or ``superseded``, so this never offers a draft beside a current version."""
    return [row for row in versions if row.get("versionState") == "current"] or [row for row in versions if row.get("versionState") == "draft"]


def _current_of(versions: list[dict[str, Any]]) -> dict[str, Any]:
    """The working record: the row marked current (the most recently touched one if a muddled lineage has several)."""
    pool = [row for row in versions if row.get("versionState") == "current"] or versions
    return max(pool, key=lambda row: (str(row.get("versionCreatedAt") or ""), int(row.get("versionNumber") or 0)))


def current_story_version(client, lineage_id: str, versions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The working (latest draft) record of the story: the one marked current, not the highest version number. ``versions`` is the story's versions when the caller has already read them."""
    versions = story_versions(client, lineage_id) if versions is None else versions
    if not versions:
        raise ValueError(f"No story found for lineage {lineage_id}.")
    return _current_of(versions)


def latest_story_version(client, lineage_id: str) -> dict[str, Any]:
    """The latest draft record. An alias of current_story_version; use published_story_version for the live text."""
    return current_story_version(client, lineage_id)


def published_story_version(client, lineage_id: str, versions: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """The record whose text is live (the source of the lineage's PublishedItem), or None when it is not published. ``versions`` is the story's versions when the caller has already read them."""
    published = client.get_record("PublishedItem", published_item_id_for(lineage_id))
    if published is None:
        return None
    source_id = published.get("sourceItemId")
    return next((row for row in (story_versions(client, lineage_id) if versions is None else versions) if row["id"] == source_id), None)


def plan_version_repair(client, lineage_id: str) -> list[dict[str, Any]]:
    """The record updates that renumber a muddled lineage by creation order and leave exactly one current record.

    Content is never touched. Records are ordered by ``createdAt`` (the server's creation time; ``id`` breaks ties),
    numbered 1..n, and chained through ``previousVersionId``. The current record is the live one when the story is
    published, otherwise the most recently created.
    """
    rows = client.list_by_index("itemsByLineageAndVersion", lineage_id)
    if not rows:
        raise ValueError(f"No story found for lineage {lineage_id}.")
    ordered = sorted(rows, key=lambda row: (str(row.get("createdAt") or ""), row["id"]))
    published = published_story_version(client, lineage_id)
    current_id = published["id"] if published else ordered[-1]["id"]
    updates = []
    for index, row in enumerate(ordered):
        wanted = {
            "versionNumber": index + 1,
            "versionState": "current" if row["id"] == current_id else "superseded",
            "previousVersionId": ordered[index - 1]["id"] if index else None,
        }
        changes = {key: value for key, value in wanted.items() if row.get(key) != value}
        # The head stage key follows the version state: the one current row carries its stage, every other row none. The row that stays
        # current is written too when its key is missing or wrong, so a repaired story is in the head stage index exactly once.
        key = head_stage_fields({**row, **changes})["headStageKey"]
        stored = str(row.get("headStageKey") or "").rsplit("#", 1)[-1] or None
        if changes or key != stored:
            update = {"id": row["id"], **changes, "headStageKey": key}
            if row.get("updatedAt"):
                update["updatedAt"] = row["updatedAt"]   # a repair is not a change of the story: no card jumps to the top
            updates.append(update)
    return updates


def repair_story_versions(client, lineage_id: str, *, apply: bool = False) -> list[dict[str, Any]]:
    """Plans (and with ``apply`` performs) plan_version_repair. Returns the planned updates."""
    updates = plan_version_repair(client, lineage_id)
    if apply:
        for update in updates:
            client.update_record("Item", update)
    return updates


def planned_version_record_id(client, lineage_id: str) -> str:
    """The id `save_story_version` will give the next version of this story (for dry runs)."""
    versions = story_versions(client, lineage_id)
    if not versions:
        raise ValueError(f"No story found for lineage {lineage_id}.")
    next_number = max(int(row.get("versionNumber") or 1) for row in versions) + 1
    return next_version_record_id(lineage_id, next_number, {row["id"] for row in versions})


def next_version_record_id(lineage_id: str, version_number: int, taken_ids: set[str]) -> str:
    """The record id for a new version: `<lineage>-v<n>`, skipping ids already used in the lineage.

    Ids written by other paths (for example a draft saved under a renamed slug) can already hold
    `<lineage>-v<n>` with a different version number, so the id is chosen to be free, not derived blindly.
    """
    suffix = version_number
    while f"{lineage_id}-v{suffix}" in taken_ids:
        suffix += 1
    return f"{lineage_id}-v{suffix}"


def save_story_version(
    client,
    lineage_id: str,
    *,
    front_matter_yaml: str | None,
    body_markus: str,
    actor: str,
    change_reason: str,
    now: str | None = None,
    stage: str | None = None,
    media_rows: Callable[[str], list[dict[str, Any]]] | None = None,
    machine_write: dict[str, str] | None = None,
    item_type: str | None = None,
    measurements: dict[str, Any] | None = None,
    overrides: dict[str, Any] | None = None,
    metadata_updates: dict[str, Any] | None = None,
    expected_current_id: str | None = None,
    atomic_persist: Callable[[str, str, dict[str, Any]], None] | None = None,
    carry_localization_provenance: bool = True,
    rewrite: bool = False,
) -> dict[str, Any]:
    """Records the next draft version of a story and marks the previous latest version superseded.

    ``media_rows`` maps the new version's id to the ``MediaAsset`` rows to store on it (``stories save-revision --images``).
    ``item_type`` gives the new version another Story type (the type is a field of the version, not of the lineage); the published version keeps the
    type it was published with, so the live address does not move until the new version is published.
    ``measurements`` (``story_measure.story_measurements``) are kept in the new version's metadata; a version saved without them has none, never the previous version's.
    ``rewrite`` says the saver judges this version a rewrite (the claims, the argument or the structure changed); otherwise it is a tweak, and the
    copy edit, the review lenses and skips keep their answers (``story_change_kind``). It is stored on the version and never carried to the next one.
    ``overrides`` replaces columns of the new row (``papyrus pods load`` sets the section this way); ``metadata_updates`` replaces keys of the new version's metadata.

    When supplied, ``expected_current_id`` requires ``atomic_persist``. The hook must
    atomically check the exact lineage and current state, require the new ID to be
    absent, and create the draft with its carried MediaAsset rows (``carried_media_rows``)
    while superseding the expected version. It must raise if any condition fails, and
    nothing is written after it returns.
    """
    now = now or utc_now_iso()
    versions = story_versions(client, lineage_id)
    if not versions:
        raise ValueError(f"No story found for lineage {lineage_id}.")
    latest = _current_of(versions)
    if (expected_current_id is None) != (atomic_persist is None):
        raise ValueError("Expected current version and atomic persistence must be supplied together.")
    if expected_current_id is not None:
        current = working_rows(versions)
        if len(current) != 1 or current[0]["id"] != expected_current_id:
            raise ValueError("stale_version: The current Story changed; reload it before saving.")
    next_number = max(int(row.get("versionNumber") or 1) for row in versions) + 1
    record_id = next_version_record_id(lineage_id, next_number, {row["id"] for row in versions})
    fields = ItemFields(
        type=require_story_type(item_type, "The Story type") if item_type and item_type != latest["type"] else latest["type"],
        slug=(overrides or {}).get("slug", latest["slug"]),
        section=(overrides or {}).get("section", latest.get("section")),
        front_matter_yaml=front_matter_yaml,
        body_markus=body_markus,
        aliases=list((overrides or {}).get("aliases", latest.get("aliases")) or []),
    )
    from .publishing import story_language_for_translation, with_tweet_snapshots

    previous_metadata = json.loads(latest.get("metadata") or "{}") if isinstance(latest.get("metadata"), str) else dict(latest.get("metadata") or {})
    fields.front_matter_yaml = with_tweet_snapshots(fields.front_matter_yaml, fields.body_markus, previous_metadata.get("frontMatterYaml"),
                                                   language=story_language_for_translation(client, latest) if "::tweet{" in (fields.body_markus or "") else None)
    envelope = _derive_or_raise(fields.front_matter_yaml, fields.body_markus)
    columns = columns_from_front_matter(_load_front_matter(fields.front_matter_yaml))
    for key in ("title", "headline"):
        if not columns.get(key):
            carried = next((row.get(key) for row in versions if row.get(key)), None)
            if carried:
                columns[key] = carried
    metadata = json.loads(latest.get("metadata") or "{}") if isinstance(latest.get("metadata"), str) else dict(latest.get("metadata") or {})
    metadata["frontMatterYaml"] = fields.front_matter_yaml
    metadata.pop("measurements", None)
    metadata.pop("revisionKind", None)   # what kind of revision a version is belongs to that save alone
    if rewrite:
        metadata["revisionKind"] = "rewrite"
    if measurements is not None:
        metadata["measurements"] = measurements
    metadata.update(metadata_updates or {})
    apply_stamp(metadata, machine_write, created=False, now=now)
    record = {
        **{name: value for name, value in _without_server_fields(latest).items() if name not in SCHEDULE_FIELDS},   # the schedule moves to the new version below (story_schedule.carry_forward), under a claim the run can win
        **compact_dict(columns),
        **(overrides or {}),
        "id": record_id,
        "lineageId": lineage_id,
        "versionNumber": next_number,
        "previousVersionId": latest["id"],
        "versionState": "current",
        "versionCreatedAt": now,
        "versionCreatedBy": actor,
        "changeReason": change_reason,
        "status": "draft",
        **_status_keys(fields.type, fields.section, "draft"),
        "bodyMarkus": fields.body_markus,
        "bodyIr": to_aws_json(envelope),
        "metadata": to_aws_json(metadata),
        "contentHash": _source_content_hash(fields),
        "publishedAt": latest.get("publishedAt"),   # the Story's first publication, carried to every version
        "versionPublishedAt": None,                 # this version has not gone live yet
        "versionPublishedBy": None,
        "type": fields.type,
    }
    from .story_provenance import current_provenance
    from uuid import uuid4

    # A version can copy text and metadata from its predecessor; authorship belongs to this save.
    record.pop("provenance", None)
    record["operationId"] = str(uuid4())
    if current_provenance() is not None:
        record["provenance"] = current_provenance()
    if stage:
        record["stage"] = require_content_item_stage(stage)
    record.update(head_stage_fields(record))   # the new version is the head; the rows superseded below leave the head stage index
    carry_item_stars(latest, record)   # the editors' rating of the Story belongs to the Story, not to one version
    if atomic_persist is not None:
        atomic_persist(lineage_id, expected_current_id, compact_dict(record))
    else:
        client.create_record("Item", compact_dict(record))
        for row in (media_rows(record_id) if media_rows else []):
            client.upsert("MediaAsset", version_media_row(media_change(row), record))
        _carry_media_forward(client, record_id, envelope, fields.front_matter_yaml, versions)
        for row in versions:
            if row.get("versionState") == "current" or row["id"] == latest["id"]:
                client.update_record("Item", superseding_update(row))
    if carry_localization_provenance and translation_original(record, getattr(client, "tenant_id", None)) is not None:
        from .localize.record import carry_provenance

        carry_provenance(client, latest, record)   # a translation saved the ordinary way keeps its alignment: the next translation run reads it
    from .publishing import link_embedded_references

    link_embedded_references(client, record, fields.body_markus, actor=actor)
    from .story_schedule import carry_forward_quietly

    carry_forward_quietly(client, record)   # the Story's schedule follows its newest version, so a tweak is what publishes at the scheduled time
    from .story_checklist import reopen_after_save

    reopen_after_save(client, record, versions)   # a text edit reopens the steps that reviewed the old text, once, as the version is saved
    return record


def version_media_row(row: dict[str, Any], version: dict[str, Any]) -> dict[str, Any]:
    """A version's ``MediaAsset`` row belongs to that version's tenant. The new version takes its ``tenantId`` from its predecessor, so a client
    with no tenant scope still writes a tenant's Item; its picture rows must carry the same tenant, or the story history, which reads only a
    version's own tenant's rows, shows the picture as unavailable (PPY-716252). A tenant client stamps the same value again."""
    tenant = version.get("tenantId")
    return {**row, "tenantId": tenant} if tenant else row


def superseding_update(row: dict[str, Any]) -> dict[str, Any]:
    """The one update that supersedes a version: its state, its head stage key cleared (it leaves the head stage index), and its own ``updatedAt``
    passed back so the update does not stamp it as freshly changed (AppSync sets ``updatedAt`` to now when the input has none, and the old stage
    index sorts by it)."""
    update = {"id": row["id"], "versionState": "superseded", **head_stage_fields(row, head=False)}
    if row.get("updatedAt"):
        update["updatedAt"] = row["updatedAt"]
    return update


def referenced_media_paths(envelope: dict[str, Any], front_matter_yaml: str | None) -> list[str]:
    """The stored pictures a version names, in order: each body image's ``src`` and ``srcDark`` and each picture the front matter names
    (``image``, ``cover``, ``thumbnail``, ``ogImage`` and their Night ``...Dark`` twins). Remote addresses are not stored assets, and neither is a rendition
    (``assets/responsive/...``), which the renditions function makes from a stored picture."""
    from .projection.stored import FRONT_MATTER_IMAGE_KEYS, parse_front_matter
    from .story_illustration import normalize_path

    named = [value for image in (envelope.get("papyrus", {}).get("images") or {}).values() for value in (image.get("src"), image.get("srcDark"))]
    front_matter = parse_front_matter(front_matter_yaml)
    named += [front_matter.get(key) for key in FRONT_MATTER_IMAGE_KEYS]
    paths: list[str] = []
    for value in named:
        path = normalize_path(value) if isinstance(value, str) else ""
        if path and "://" not in path and not path.startswith("assets/responsive/") and path not in paths:
            paths.append(path)
    return paths


def carried_media_rows(client, new_item_id: str, envelope: dict[str, Any], front_matter_yaml: str | None,
                       earlier_versions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """The MediaAsset rows the new version needs for every stored picture it names (see ``referenced_media_paths``), both files of a Day and Night pair,
    and the named paths no version of the Story stores.

    Media is keyed by item version id, so a saved version starts with none and would fail the publish check ``image-missing``. Each missing path is copied
    from the most recent earlier version that has a row for it; no bytes move. Nothing is written.
    """
    from .markus_import import media_id_for
    from .story_illustration import normalize_path

    wanted = referenced_media_paths(envelope, front_matter_yaml)
    if not wanted:
        return [], []

    def src_path_of(row: dict[str, Any]) -> str | None:
        metadata = row.get("metadata")
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except ValueError:
                return None
        return normalize_path((metadata or {}).get("srcPath")) or None

    have = {src_path_of(row) for row in client.list_by_index("mediaAssetsByItemAndSortKey", new_item_id)}
    pending = [src for src in wanted if src not in have]
    rows: list[dict[str, Any]] = []
    for version in sorted(earlier_versions, key=lambda row: int(row.get("versionNumber") or 0), reverse=True):
        if not pending:
            break
        by_src = {src_path_of(row): row for row in client.list_by_index("mediaAssetsByItemAndSortKey", version["id"])}
        for src in [src for src in pending if src in by_src]:
            row = {k: v for k, v in _without_server_fields(by_src[src]).items()}
            row["id"] = media_id_for(new_item_id, src)
            row["itemId"] = new_item_id
            rows.append(version_media_row(media_change(row), version))   # the Story's versions share one tenant
            pending.remove(src)
    return rows, pending


def _carry_media_forward(client, new_item_id: str, envelope: dict[str, Any], front_matter_yaml: str | None, earlier_versions: list[dict[str, Any]]) -> None:
    """Writes the rows ``carried_media_rows`` finds, one by one, for a version saved outside a transaction or repaired after one."""
    rows, _ = carried_media_rows(client, new_item_id, envelope, front_matter_yaml, earlier_versions)
    for row in rows:
        client.upsert("MediaAsset", row)


def with_claimed_public_id(client, item: dict[str, Any], now: str) -> dict[str, Any]:
    """A new Story's first row, after its public id is claimed (``public_id_claims.claim_new_story``): unchanged, or with ``metadata.publicId`` pinned when
    the computed id was another Story's. Called before the row is written, by every path that makes a Story from nothing."""
    from .public_id_claims import claim_new_story
    from .story_public_id import PUBLIC_ID_KEY

    metadata = item.get("metadata")
    metadata = json.loads(metadata) if isinstance(metadata, str) and metadata.strip() else dict(metadata or {}) if isinstance(metadata, dict) else {}
    pinned = claim_new_story(client, item, metadata, now=now)
    if not pinned:
        return item
    return {**item, "metadata": to_aws_json({**metadata, PUBLIC_ID_KEY: pinned})}


def create_story(client, *, title: str, section_key: str | None, stage: str = "idea", summary: str | None = None,
                 actor: str, now: str | None = None, item_type: str | None = None) -> dict[str, Any]:
    """Records a new story (the first Item of a new lineage) at the idea or reporting stage. ``item_type`` is the Story type (``article``, ``post``,
    ...); without one the site's default applies, else the story is ``untyped`` and cannot be published until a type is chosen."""
    from .content_item_lifecycle import build_new_content_item_version, content_item_lineage_id_for_first_work
    from .records import apply_record_changes, build_record_changes

    if stage not in ("idea", "reporting"):
        raise ValueError("stage must be idea or reporting.")
    if section_key:
        from .editorial_context import find_section

        section = find_section(client, section_key)   # the id, slug or name that `editorial context --section` takes
        if not section:
            raise ValueError(f"Unknown NewsroomSection {section_key}.")
        section_key = section["id"]
    now = now or utc_now_iso()
    lineage_id = content_item_lineage_id_for_first_work(title=title, first_assignment_id=f"story-create-{now}")
    item = build_new_content_item_version(
        lineage_id=lineage_id, title=title, summary=summary or title, section_key=section_key, stage=stage, actor_label=actor, now=now,
        item_type=item_type,
    )
    item = with_claimed_public_id(client, item, now)
    apply_record_changes(client, build_record_changes(client, [{"modelName": "Item", "expected": item}]))
    from .story_checklist import ensure_for_new_story

    ensure_for_new_story(client, lineage_id)   # every path that makes a Story makes its checklist
    return item


def advance_stage(stage: str | None) -> str:
    """The stage after this one on the board, for stages before publication."""
    order = [name for name in CONTENT_ITEM_STAGES if name not in ("published", "held", "spiked")]
    current = stage or "idea"
    if current not in order:
        raise ValueError(f"Stage {current!r} has no next stage to advance to; pass --stage.")
    index = order.index(current)
    if index + 1 >= len(order):
        raise ValueError(f"Stage {current!r} is the last before publication; publish the story instead.")
    return order[index + 1]


STAGE_MOVES_KEY = "stageMoves"
MAX_STAGE_MOVES = 20


def move_story_stage(client, lineage_id: str, stage: str, *, actor: str, reason: str | None = None, now: str | None = None,
                     persist: Callable[[dict[str, Any]], None] | None = None, wakes_nobody: bool = False) -> dict[str, Any]:
    """Moves a story to a board stage (the Item stage update a card move makes). The move is recorded on the Item version's metadata (``stageMoves``), never as a Message.

    ``persist`` receives the one update to write (the row's id and the changed fields) in place of ``client.update_record("Item", ...)``: the stories commands pass a
    write that is conditional on the version and revision the caller read.

    ``wakes_nobody`` is for a bulk migration of the board itself: the move is recorded with ``bulkMigration`` and the Item change feed makes no stage entry of it, so
    moving every Story out of a removed stage does not wake the agents of the stages they land in. The checklist steps the move creates or closes are marked the same
    way and are no step change either."""
    require_content_item_stage(stage)
    latest = latest_story_version(client, lineage_id)
    previous = latest.get("stage") or "idea"
    if previous == stage:
        return {"changed": False, "stage": stage, "from": previous, "itemId": latest["id"]}
    if stage == REVIEW_STAGE:   # ready for review only once every development step is closed
        from .story_checklist import require_development_complete

        require_development_complete(client, lineage_id)
    now = now or utc_now_iso()
    # The stage changes in place on the version, so the version itself keeps who moved it, when and why (`stories show` lists them).
    metadata = json.loads(latest.get("metadata") or "{}") if isinstance(latest.get("metadata"), str) else dict(latest.get("metadata") or {})
    moves = [move for move in metadata.get(STAGE_MOVES_KEY) or [] if isinstance(move, dict)]
    from .story_provenance import version_authorship
    moves.append({"at": now, "from": previous, "to": stage, "by": actor, "reason": reason, **version_authorship(), **({"bulkMigration": True} if wakes_nobody else {})})
    metadata[STAGE_MOVES_KEY] = moves[-MAX_STAGE_MOVES:]
    update = {"id": latest["id"], "stage": stage, **head_stage_fields({**latest, "stage": stage}), "updatedAt": now, "metadata": to_aws_json(metadata)}
    if persist is not None:
        persist(update)
    else:
        client.update_record("Item", update)
    from .story_checklist import sync_quietly

    sync_quietly(client, lineage_id, wakes_nobody=wakes_nobody)   # a change: the checklist catches up with the template and the evidence
    return {"changed": True, "stage": stage, "from": previous, "itemId": latest["id"]}


OUTLINE_KEY = "outline"


def mark_story_outline(client, record: dict[str, Any], *, actor: str, now: str | None = None) -> dict[str, Any]:
    """Marks a saved version as the Story's outline, in place on the version's metadata (``outline``); the draft step counts versions after it."""
    now = now or utc_now_iso()
    stored = client.get_record("Item", record["id"]) or record
    metadata = json.loads(stored.get("metadata") or "{}") if isinstance(stored.get("metadata"), str) else dict(stored.get("metadata") or {})
    marker = {"versionId": record["id"], "versionNumber": int(record.get("versionNumber") or 1), "at": now, "by": actor}
    metadata[OUTLINE_KEY] = marker
    client.update_record("Item", {"id": record["id"], "metadata": to_aws_json(metadata)})
    from .story_checklist import sync_quietly

    # The save that wrote the version ran before the marker existed, so the checklist could not yet see the outline: bring it up to date now, so the step closes with the save.
    sync_quietly(client, record.get("lineageId") or stored.get("lineageId"), story={**stored, "metadata": to_aws_json(metadata)})   # the row just written: the lineage index may not hold it yet
    return marker


def story_reference_relation_id(lineage_id: str, reference_lineage_id: str) -> str:
    return "semantic-relation-" + hash_short(["story-reference", lineage_id, reference_lineage_id])


def current_reference(client, reference_id_or_lineage: str) -> dict[str, Any] | None:
    """A Reference by record id, or the current version of a reference lineage."""
    reference = client.get_record("Reference", reference_id_or_lineage)
    if reference is not None:
        return reference
    versions = client.list_by_index("referencesByLineageAndVersion", reference_id_or_lineage)
    current = [row for row in versions if row.get("versionState") == "current"] or versions
    return max(current, key=lambda row: int(row.get("versionNumber") or 0)) if current else None


def link_reference_to_story(
    client,
    lineage_id: str,
    reference_id: str,
    *,
    role: str | None = None,
    actor: str,
    note: str | None = None,
    citation_key: str | None = None,
    now: str | None = None,
    assignment_id: str | None = None,
    story: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attaches a reference to a story, or changes its role (consulted to cited) when already attached. ``assignment_id`` records the research Assignment that found it.

    ``story`` is the story's record when the caller has just read or written it by id. Without it the record is found through the ``itemsByLineageAndVersion`` index,
    which is eventually consistent: asked for in the moment after the story was created, it can answer with nothing and raise ``No story found for lineage ...``
    (the idea pipeline hit exactly that when it filed an idea and linked its References in the same breath)."""
    role = normalize_role(role)
    now = now or utc_now_iso()
    story = story or latest_story_version(client, lineage_id)
    reference = current_reference(client, reference_id)
    if reference is None:
        raise ValueError(f"Reference not found: {reference_id}")
    reference_lineage_id = reference.get("lineageId") or reference_id
    relation_id = story_reference_relation_id(lineage_id, reference_lineage_id)
    existing = client.get_record("SemanticRelation", relation_id)
    previous_metadata = {}
    if existing and isinstance(existing.get("metadata"), str):
        previous_metadata = json.loads(existing["metadata"] or "{}")
    if previous_metadata.get("role") == BASED_ON:
        role = BASED_ON  # the strongest statement about a reference is never weakened by a later citation
    role = role or previous_metadata.get("role")   # linking again with no role keeps the one it has
    if (existing and existing.get("relationState") == "current" and role == previous_metadata.get("role") and not (note and note != previous_metadata.get("note"))
            and not (citation_key and citation_key != previous_metadata.get("citationKey")) and not (assignment_id and assignment_id != previous_metadata.get("assignmentId"))):
        return {"relationId": relation_id, "role": role, "outcome": "exists", "referenceLineageId": reference_lineage_id}   # nothing to change: write nothing, render nothing
    metadata = {
        **previous_metadata,
        "kind": "story.reference",
        **({"role": role} if role else {}),
        "addedBy": previous_metadata.get("addedBy") or actor,
        "addedAt": previous_metadata.get("addedAt") or now,
        "updatedBy": actor,
        "updatedAt": now,
    }
    if note:
        metadata["note"] = note
    if citation_key:
        metadata["citationKey"] = citation_key
    if assignment_id:
        metadata["assignmentId"] = assignment_id
    subject_state_key = f"item#{lineage_id}#current"
    object_state_key = f"reference#{reference_lineage_id}#current"
    record = {
        "id": relation_id,
        "relationState": "current",
        "predicate": STORY_REFERENCE_PREDICATE,
        **STORY_REFERENCE_RELATION_FIELDS,
        "subjectKind": "item",
        "subjectId": story["id"],
        "subjectLineageId": lineage_id,
        "subjectVersionNumber": story.get("versionNumber"),
        "objectKind": "reference",
        "objectId": reference["id"],
        "objectLineageId": reference_lineage_id,
        "objectVersionNumber": reference.get("versionNumber"),
        "subjectStateKey": subject_state_key,
        "objectStateKey": object_state_key,
        "objectSubjectStateKey": f"{object_state_key}#item",
        "predicateObjectStateKey": f"{STORY_REFERENCE_PREDICATE}#{object_state_key}",
        "subjectVersionKey": f"item#{story['id']}",
        "objectVersionKey": f"reference#{reference['id']}",
        "score": 1,
        "rank": 1,
        "reviewRecommended": False,
        "importedAt": now,
        "metadata": json.dumps(metadata, sort_keys=True),
        "newsroomFeedKey": "story-references",
    }
    from .reference_links import story_relationship_operation

    record.update(story_relationship_operation(record["subjectKind"], record["objectKind"]))
    try:
        outcome = client.upsert("SemanticRelation", record)
    except Exception as error:  # noqa: BLE001 - only the one refusal below is answered; anything else is raised as it was
        if not (existing and _update_refused(error)):
            raise
        # A signed-in editor's token may create a SemanticRelation but never update one (the model is append-only for the groups). The refusal
        # is certain (nothing was written), so the role change goes through the site's own route, which changes only a Story source's role,
        # citation key and note. The IAM lane never gets here: its rule allows the update.
        if role is None:   # no label to change: the link is there and nothing else may be rewritten by an editor's token
            return {"relationId": relation_id, "role": previous_metadata.get("role"), "outcome": "exists", "referenceLineageId": reference_lineage_id}
        changed = set_story_reference_role(client, relation_id, role=role, citation_key=citation_key, note=note)
        return {"relationId": relation_id, "role": changed.get("role") or role, "outcome": "updated", "referenceLineageId": reference_lineage_id}
    return {"relationId": relation_id, "role": role, "outcome": outcome, "referenceLineageId": reference_lineage_id}


SET_STORY_REFERENCE_ROLE_MUTATION = """
mutation SetStoryReferenceRole($relationId: ID!, $role: String!, $citationKey: String, $note: String, $provenance: StoryActorProvenanceInput, $operationId: String!) {
  setStoryReferenceRole(relationId: $relationId, role: $role, citationKey: $citationKey, note: $note, provenance: $provenance, operationId: $operationId) {
    ok relationId role previousRole citationKey
  }
}
"""


def _update_refused(error: BaseException) -> bool:
    return "Not Authorized to access updateSemanticRelation" in str(error)


def set_story_reference_role(client, relation_id: str, *, role: str, citation_key: str | None = None, note: str | None = None) -> dict[str, Any]:
    """Changes the role of a source already attached to a Story through the site's ``setStoryReferenceRole`` route (editor and admin groups).

    The site stamps who changed it from the sign-in and refuses any relation that is not a Story source, so no other relation can be rewritten this way."""
    role = normalize_role(role)
    if role is None:
        raise ValueError("The route changes a role to a label; give one.")
    from .story_provenance import version_authorship

    variables = {"relationId": relation_id, "role": role, "citationKey": citation_key, "note": note, **version_authorship()}
    try:
        data = client.graphql(SET_STORY_REFERENCE_ROLE_MUTATION, variables)
    except Exception as error:  # noqa: BLE001 - re-raised with the reason a site that predates the route gives
        if "setStoryReferenceRole" in str(error) and ("Cannot query field" in str(error) or "FieldUndefined" in str(error) or "Unknown field" in str(error)):
            raise RuntimeError(
                "This site's backend predates the setStoryReferenceRole route, so a signed-in editor cannot change the role of a source already attached. "
                "Until the site's backend is deployed, ask an operator to run the same command with AWS credentials (PAPYRUS_GRAPHQL_AUTH=iam). "
                "A source attached for the first time can still be attached as cited directly."
            ) from error
        raise
    return (data or {}).get("setStoryReferenceRole") or {}


def stories_based_on_reference(client, reference_lineage_id: str) -> list[dict[str, Any]]:
    """The stories (by lineage id) whose ``uses_evidence`` link names this reference, each with its role."""
    relations = client.list_semantic_relations_by_object_state(f"reference#{reference_lineage_id}#current")
    rows: list[dict[str, Any]] = []
    for relation in relations:
        if relation.get("predicate") != STORY_REFERENCE_PREDICATE or relation.get("subjectKind") != "item":
            continue
        metadata = json.loads(relation["metadata"]) if isinstance(relation.get("metadata"), str) and relation["metadata"] else {}
        rows.append({"relationId": relation["id"], "storyLineageId": relation.get("subjectLineageId"), "role": metadata.get("role"),
                     "assignmentId": metadata.get("assignmentId")})
    return rows


def story_references(client, lineage_id: str) -> list[dict[str, Any]]:
    """The references attached to the story, each with its role and who added it."""
    relations = client.list_by_index("semanticRelationsBySubjectState", f"item#{lineage_id}#current")
    rows: list[dict[str, Any]] = []
    for relation in relations:
        if relation.get("predicate") != STORY_REFERENCE_PREDICATE or relation.get("objectKind") != "reference":
            continue
        metadata = json.loads(relation["metadata"]) if isinstance(relation.get("metadata"), str) and relation["metadata"] else {}
        rows.append({
            "relationId": relation["id"],
            "referenceLineageId": relation.get("objectLineageId"),
            "referenceId": relation.get("objectId"),
            "role": metadata.get("role"),
            "note": metadata.get("note"),
            "citationKey": metadata.get("citationKey"),
            "addedBy": metadata.get("addedBy"),
            "addedAt": metadata.get("addedAt"),
        })
    return rows


def ensure_story_thread(client, lineage_id: str, *, now: str) -> dict[str, Any]:
    thread_id = story_thread_id(lineage_id)
    existing = client.get_record("MessageThread", thread_id)
    if existing is not None:
        return existing
    story = latest_story_version(client, lineage_id)
    record = {
        "id": thread_id,
        "threadKind": STORY_THREAD_KIND,
        "status": "active",
        "title": story.get("headline") or story.get("title") or lineage_id,
        "primaryAnchorKind": "item",
        "primaryAnchorId": story["id"],
        "primaryAnchorLineageId": lineage_id,
        "primaryAnchorKey": story_anchor_key(lineage_id),
        "messageCount": 0,
        "createdAt": now,
        "updatedAt": now,
        "newsroomFeedKey": "messages",
    }
    client.create_record("MessageThread", record)
    return record


MESSAGE_SEQUENCE_ATTEMPTS = 5


def append_story_message(
    client,
    lineage_id: str,
    *,
    body: str,
    summary: str,
    author_label: str | None = None,
    message_kind: str = "note",
    reference_lineage_id: str | None = None,
    version_number: int | None = None,
    as_person: bool = False,
    now: str | None = None,
) -> dict[str, Any]:
    """Adds one message to the story's reporting thread: ordered, time stamped and attributed.

    Messages come only from people, and the backend says who wrote one. With ``as_person`` (a signed-in editor or admin) the message goes
    through the ``postMessage`` mutation, which stamps the author from the sign-in; ``author_label`` is then ignored, and the label is the
    person's own. Without it (the IAM lane, an operator's AWS credentials) the message is written directly and does not claim a person
    wrote it: its role is ``system`` and its author kind ``operator``, labelled with ``author_label``.

    The message id comes from its sequence number, so a writer that lost a race for the number is refused and tries the next one.
    Nothing is returned as saved unless the message itself was saved."""
    from .post_message import is_sequence_conflict, post_message

    if message_kind not in STORY_MESSAGE_KINDS:
        raise ValueError(f"message kind must be one of {', '.join(STORY_MESSAGE_KINDS)}.")
    if not as_person and not (author_label or "").strip():
        raise ValueError("--author-label is required on the IAM lane, where there is no sign-in to name the author.")
    now = now or utc_now_iso()
    thread = ensure_story_thread(client, lineage_id, now=now)
    metadata = {"kind": "story.message", "storyLineageId": lineage_id}
    if reference_lineage_id:
        metadata["referenceLineageId"] = reference_lineage_id
    if version_number is not None:
        metadata["versionNumber"] = version_number
    for attempt in range(1, MESSAGE_SEQUENCE_ATTEMPTS + 1):
        sequence_number = _next_thread_sequence(client, thread)
        message_id = f"message-story-{safe_id(lineage_id)}-{sequence_number:05d}"
        message = {
            "id": message_id,
            "messageKind": message_kind,
            "messageDomain": "newsroom",
            "status": "active",
            "summary": summary,
            "source": "newsroom",
            "threadId": thread["id"],
            "sequenceNumber": sequence_number,
            "messageType": "text",
            "content": body,
            "responseTarget": "none",
            "responseStatus": "COMPLETED",
            "metadata": json.dumps(metadata, sort_keys=True),
            "newsroomFeedKey": "messages",
        }
        try:
            if as_person:
                saved = post_message(client, message)
                created_at = saved.get("createdAt") or now
                message.update({key: saved[key] for key in ("authorSub", "authorLabel", "role", "createdAt") if saved.get(key)})
            else:
                message.update({"authorLabel": author_label, "authorKind": "operator", "role": "system", "createdAt": now, "updatedAt": now})
                client.create_record("Message", message)
                created_at = now
            break
        except Exception as error:  # noqa: BLE001 - only a lost race for the number is retried
            if not is_sequence_conflict(error) or attempt >= MESSAGE_SEQUENCE_ATTEMPTS:
                raise
            thread = client.get_record("MessageThread", thread["id"]) or thread
    try:
        client.update_record("MessageThread", {"id": thread["id"], "messageCount": sequence_number, "lastMessageId": message_id, "lastMessageAt": created_at, "updatedAt": now})
    except Exception as error:  # noqa: BLE001 - the message is saved; only the thread's summary line is behind
        message["threadWarning"] = str(error)
    return message


def story_messages(client, lineage_id: str) -> list[dict[str, Any]]:
    """The Story's Messages, oldest first: every active, undeleted Message on its ``story_reporting`` and ``story_conversation`` threads."""
    rows: list[dict[str, Any]] = []
    for thread in client.list_by_index("messageThreadsByAnchor", story_anchor_key(lineage_id)):
        if thread.get("threadKind") not in (STORY_THREAD_KIND, "story_conversation"):
            continue
        rows.extend(
            row for row in client.list_by_index("messagesByThreadAndSequence", thread["id"])
            if row.get("status", "active") == "active" and not row.get("deletedAt")
        )
    return sorted(rows, key=lambda row: (str(row.get("createdAt") or ""), int(row.get("sequenceNumber") or 0), str(row.get("id"))))


def _next_thread_sequence(client, thread: dict[str, Any]) -> int:
    """One more than the highest number in the thread, from its Messages as well as its count (a count can lag a saved Message)."""
    numbers = [int(row.get("sequenceNumber") or 0) for row in client.list_by_index("messagesByThreadAndSequence", thread["id"])]
    return max([int(thread.get("messageCount") or 0), *numbers]) + 1


def link_found_references_as_consulted(client, lineage_id: str, reference_ids: list[str], *, actor: str, note: str | None = None,
                                       now: str | None = None, assignment_id: str | None = None) -> list[str]:
    """Links References a run found to the story as ``consulted``. A Reference the story already has, in any role, is left as it is (a citation is never downgraded)."""
    already = {row["referenceLineageId"] for row in story_references(client, lineage_id)}
    linked: list[str] = []
    for reference_id in reference_ids:
        reference = current_reference(client, reference_id)
        if reference is None or (reference.get("lineageId") or reference["id"]) in already:
            continue
        result = link_reference_to_story(client, lineage_id, reference["id"], role="consulted", actor=actor, note=note, now=now,
                                         assignment_id=assignment_id)
        already.add(result["referenceLineageId"])
        linked.append(result["referenceLineageId"])
    return linked
