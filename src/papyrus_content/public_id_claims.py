"""One row per public id: the owner of a Story's address segment (``/<type base>/<public id>/<slug>/``) is the Story's language group.

A Story claims its public id when it is created (``claim_new_story``; Ryan, 2026-12-11), so a draft has a stable newsroom link
(``/newsroom/stories/<public id>/``) and preview address from its first day, and no two Stories ever share an id. A new Story whose computed id is
already another Story's is given a fresh random id, pinned in ``metadata.publicId``, so creating a Story is never refused for a hash collision.
Publishing claims the id again (computed or pinned) with the same conditional create (``create_record_if_absent``): republishing the Story that owns
the id succeeds, a pinned id another Story holds is refused, and a Story that changes its pinned id releases the old claim. A claim is a catalog row
(ids only, no text). ``backfill_public_id_claims`` writes the claims of the Stories created before claims existed, published or not, and reports a
clash instead of overwriting it; a site's uniqueness can be trusted once that has run.
"""
from __future__ import annotations

import secrets
from typing import Any

from .item_language import item_language_group
from .options import parse_options
from .story_public_id import PUBLIC_ID_KEY, PublicIdError, checked_override, public_id_for, story_public_id

CLAIM_MODEL = "PublicIdClaim"


class PublicIdTaken(Exception):
    """The public id is already claimed by another Story's language group."""

    def __init__(self, public_id: str, owner_group: str | None, other_lineage: str | None = None) -> None:
        self.public_id, self.owner_group, self.other_lineage = public_id, owner_group, other_lineage
        super().__init__(f"The public id {public_id!r} is already the public id of another published Story ({other_lineage or owner_group}). Pin a different one.")


def claim_id(client, public_id: str) -> str:
    """The row id of a claim: tenant-prefixed on a tenant's client, so two tenants of one table never share a claim."""
    tenant = getattr(client, "tenant_id", None)
    return f"{tenant}#{public_id}" if tenant else public_id


def _claim_row(client, public_id: str, group: str, lineage_id: str | None, now: str | None) -> dict[str, Any]:
    row: dict[str, Any] = {"id": claim_id(client, public_id), "publicId": public_id, "languageGroupId": group}
    if lineage_id:
        row["itemLineageId"] = lineage_id
    if now:
        row["claimedAt"] = now
    return row


def claim_public_id(client, public_id: str, group: str, *, lineage_id: str | None = None, now: str | None = None) -> None:
    """Make ``group`` the owner of ``public_id``: a conditional create, or nothing when the same group already owns it. Raises PublicIdTaken when another does."""
    for _ in range(2):
        if client.create_record_if_absent(CLAIM_MODEL, _claim_row(client, public_id, group, lineage_id, now)):
            return
        owner = client.get_record(CLAIM_MODEL, claim_id(client, public_id))
        if owner is None:   # released between the failed create and the read: claim again
            continue
        if owner.get("languageGroupId") == group:
            return
        raise PublicIdTaken(public_id, owner.get("languageGroupId"), owner.get("itemLineageId"))
    raise PublicIdTaken(public_id, None)


def release_public_id(client, public_id: str, group: str) -> bool:
    """Give up ``group``'s claim on ``public_id``; a claim another group owns is left alone. True when a claim was deleted."""
    owner = client.get_record(CLAIM_MODEL, claim_id(client, public_id))
    if owner is None or owner.get("languageGroupId") != group:
        return False
    client.delete_record(CLAIM_MODEL, claim_id(client, public_id))
    return True


def claim_for_publish(client, item: dict, metadata: dict, previous_published: dict | None, *, now: str | None = None) -> str:
    """Claim the public id a publish of ``item`` gives its Story, and release the one its last publication held when the id changed. Returns the id.

    A pinned id that is malformed is refused here too (``PublicIdError``)."""
    pinned = checked_override(metadata.get(PUBLIC_ID_KEY))
    group = item_language_group(item).split("#")[-1]
    lineage = item.get("lineageId") or item.get("id")
    public_id = public_id_for(group, pinned)
    claim_public_id(client, public_id, group, lineage_id=lineage, now=now)
    if previous_published is not None:
        try:
            before = story_public_id(previous_published, getattr(client, "tenant_id", None))
        except PublicIdError:
            before = None
        if before is not None and before != public_id:
            release_public_id(client, before, group)
    return public_id


#: How many random ids a new Story tries when its computed id is taken. Eight hex characters give four billion ids, so a second collision in a row
#: means something other than chance; the Story is then refused rather than looping.
FRESH_ID_ATTEMPTS = 5


def story_group(row: dict) -> str:
    """The bare language group a claim names for an Item row: its group, else its lineage (a new primary Story is its own group)."""
    return str(row.get("languageGroupId") or row.get("lineageId") or row.get("id") or "").split("#")[-1]


def claim_new_story(client, item: dict, metadata: dict | None = None, *, now: str | None = None, fresh_id=None) -> str | None:
    """Claim the public id of a Story that is being created, before its first row is written. Returns the id to pin in ``metadata.publicId`` when the
    computed one was already another Story's (the caller writes it with the row), else None.

    A pinned id (``metadata.publicId``) that another Story holds is refused (``PublicIdTaken``), as at publish; a malformed one raises ``PublicIdError``.
    A translation never comes here: it shares its group's claim."""
    pinned = checked_override((metadata or {}).get(PUBLIC_ID_KEY))
    group = story_group(item)
    lineage = item.get("lineageId") or item.get("id")
    try:
        claim_public_id(client, public_id_for(group, pinned), group, lineage_id=lineage, now=now)
        return None
    except PublicIdTaken:
        if pinned is not None:
            raise
    make = fresh_id or (lambda: secrets.token_hex(4))
    for _ in range(FRESH_ID_ATTEMPTS):
        candidate = make()
        try:
            claim_public_id(client, candidate, group, lineage_id=lineage, now=now)
            return candidate
        except PublicIdTaken:
            continue
    raise PublicIdTaken(public_id_for(group, None), None, lineage)


def backfill_public_id_claims(flags: list[str]) -> None:
    """``papyrus system content backfill-public-id-claims [--dry-run] [--json]``: claim the public id of every Story: the published ones, then every
    Story on the board that was never published (drafts claim their id at creation from 2026-12-11, so this catches the ones made before). Writes unless
    --dry-run; a clash is reported and never overwritten."""
    from .graphql_authoring import create_authoring_client
    from .operator_errors import require_operator_lane
    from .options import resolve_mutation_apply

    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "system content backfill-public-id-claims")
    require_operator_lane("system content backfill-public-id-claims", "PublicIdClaim records", writing=apply)
    client, _ = create_authoring_client()
    report = run_backfill(client, apply=apply)
    print(f"public-id-claims\tbackfill\t{'written' if apply else 'planned'}\t{report['claimed']} claimed\t{report['present']} already claimed\t{len(report['clashes'])} clashes")
    for clash in report["clashes"]:
        print(f"public-id-claims\tclash\t{clash['publicId']}\t{clash['story']}\towned by {clash['owner']}")
    if report["clashes"]:
        raise SystemExit(1)


def _unpublished_story_heads(client) -> list[dict[str, Any]]:
    """The current row of every Story at a stage before or beside publication, read through the head stage index (one partition per stage, then the rows
    by id for their metadata and group): no table is scanned."""
    from .content_item_lifecycle import CONTENT_ITEM_STAGES, is_story_item_type

    rows: list[dict[str, Any]] = []
    for stage in [name for name in CONTENT_ITEM_STAGES if name != "published"]:
        heads = client.list_by_index("itemsByHeadStage", stage)
        found = client.get_records_by_id("Item", [row["id"] for row in heads if row.get("id")])
        rows.extend(row for row in found.values() if is_story_item_type(row.get("type")))
    return rows


def run_backfill(client, *, apply: bool) -> dict[str, Any]:
    from .request_meter import sweep

    summaries = []
    with sweep("public-id-claims"):
        summaries = list(client.list_published_item_summaries())
    # Published Stories first: when a draft and a published Story share an id, the published one keeps it and the draft is the clash to fix.
    summaries += [{**row, "itemLineageId": row.get("lineageId") or row.get("id")} for row in _unpublished_story_heads(client)]
    report: dict[str, Any] = {"claimed": 0, "present": 0, "clashes": []}
    seen: set[tuple[str, str]] = set()
    planned_owner: dict[str, str] = {}   # who a dry run would make the owner of each id, so it can see a clash between two Stories it has not claimed yet
    tenant = getattr(client, "tenant_id", None)
    for row in summaries:
        group = (row.get("languageGroupId") or row.get("itemLineageId") or row.get("id") or "").split("#")[-1]   # as a publish names the group
        try:
            public_id = story_public_id(row, tenant)
        except PublicIdError:
            continue
        if (public_id, group) in seen:
            continue
        seen.add((public_id, group))
        owner = client.get_record(CLAIM_MODEL, claim_id(client, public_id))
        if owner is not None and owner.get("languageGroupId") == group:
            report["present"] += 1
        elif owner is not None:
            report["clashes"].append({"publicId": public_id, "story": row.get("itemLineageId") or row.get("id"), "owner": owner.get("languageGroupId")})
        elif planned_owner.get(public_id, group) != group:
            report["clashes"].append({"publicId": public_id, "story": row.get("itemLineageId") or row.get("id"), "owner": planned_owner[public_id]})
        elif apply:
            try:
                claim_public_id(client, public_id, group, lineage_id=row.get("itemLineageId"))
                report["claimed"] += 1
            except PublicIdTaken as taken:
                report["clashes"].append({"publicId": public_id, "story": row.get("itemLineageId") or row.get("id"), "owner": taken.owner_group})
        else:
            planned_owner[public_id] = group
            report["claimed"] += 1
    return report
