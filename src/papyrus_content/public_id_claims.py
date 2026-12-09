"""One row per public id: the owner of a Story's address segment (``/<type base>/<public id>/<slug>/``) is the Story's language group.

Publishing a Story claims its public id, computed or pinned, with a conditional create (``create_record_if_absent``), so two Stories can never hold one
id and no publish ever reads the published Stories to find out. Republishing the Story that owns the id succeeds; a Story that changes its pinned id
releases the old claim. A claim is a catalog row (ids only, no text). ``backfill_public_id_claims`` writes the claims of the Stories published before
claims existed and reports a clash instead of overwriting it; a site's publish refusal can be trusted once that has run.
"""
from __future__ import annotations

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


def backfill_public_id_claims(flags: list[str]) -> None:
    """``papyrus system content backfill-public-id-claims [--dry-run] [--json]``: claim the public id of every currently published Story. Writes unless --dry-run;
    a clash is reported and never overwritten."""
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


def run_backfill(client, *, apply: bool) -> dict[str, Any]:
    from .request_meter import sweep

    summaries = []
    with sweep("public-id-claims"):
        summaries = list(client.list_published_item_summaries())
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
