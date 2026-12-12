"""One row per public id: the owner of a Story's address segment (``/<type base>/<public id>/<slug>/``) is the Story's language group.

Publishing a Story claims its public id, computed or pinned, with a conditional create (``create_record_if_absent``), so two Stories can never hold one
id and no publish ever reads the published Stories to find out. Republishing the Story that owns the id succeeds; a Story that changes its pinned id
releases the old claim. A claim is a catalog row (ids only, no text). ``backfill_public_id_claims`` writes the claims of the Stories published before
claims existed and reports a clash instead of overwriting it; a site's publish refusal can be trusted once that has run.
"""
from __future__ import annotations

import json
from typing import Any, NamedTuple

from .item_language import item_language_group
from .options import parse_options
from .story_public_id import PUBLIC_ID_KEY, PublicIdError, checked_override, public_id_for, story_public_id

CLAIM_MODEL = "PublicIdClaim"
#: On a claim: the Story's slug-only page keys from before its site switched to id addresses, ``{language tag: page key}`` (Ryan, 2026-12-11). Written once by
#: ``record-pre-switch-addresses``, never grown; publishing copies it onto the published row's metadata, where the projector reads it.
LEGACY_PATHS_KEY = "legacyPaths"


class Claimed(NamedTuple):
    """What a publish's claim says: the Story's public id and its frozen pre-switch page keys (empty for a Story first published after the switch)."""

    public_id: str
    legacy_paths: dict[str, str]


def legacy_paths_of(claim: dict | None) -> dict[str, str]:
    """A claim's ``legacyPaths`` as a dict (AppSync returns AWSJSON as text)."""
    value = (claim or {}).get(LEGACY_PATHS_KEY)
    if isinstance(value, str):
        value = json.loads(value) if value.strip() else {}
    return {str(tag): str(key) for tag, key in (value or {}).items()} if isinstance(value, dict) else {}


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


def claim_public_id(client, public_id: str, group: str, *, lineage_id: str | None = None, now: str | None = None) -> dict[str, Any]:
    """Make ``group`` the owner of ``public_id``: a conditional create, or nothing when the same group already owns it. Raises PublicIdTaken when another does.
    Returns the claim row (the one just created, or the owner's as read)."""
    for _ in range(2):
        row = _claim_row(client, public_id, group, lineage_id, now)
        if client.create_record_if_absent(CLAIM_MODEL, row):
            return row
        owner = client.get_record(CLAIM_MODEL, claim_id(client, public_id))
        if owner is None:   # released between the failed create and the read: claim again
            continue
        if owner.get("languageGroupId") == group:
            return owner
        raise PublicIdTaken(public_id, owner.get("languageGroupId"), owner.get("itemLineageId"))
    raise PublicIdTaken(public_id, None)


def release_public_id(client, public_id: str, group: str) -> bool:
    """Give up ``group``'s claim on ``public_id``; a claim another group owns is left alone. True when a claim was deleted."""
    owner = client.get_record(CLAIM_MODEL, claim_id(client, public_id))
    if owner is None or owner.get("languageGroupId") != group:
        return False
    client.delete_record(CLAIM_MODEL, claim_id(client, public_id))
    return True


def claim_for_publish(client, item: dict, metadata: dict, previous_published: dict | None, *, now: str | None = None) -> Claimed:
    """Claim the public id a publish of ``item`` gives its Story, and release the one its last publication held when the id changed. Returns the id and the
    claim's frozen pre-switch page keys (read with the claim, no extra request).

    A pinned id that is malformed is refused here too (``PublicIdError``)."""
    pinned = checked_override(metadata.get(PUBLIC_ID_KEY))
    group = item_language_group(item).split("#")[-1]
    lineage = item.get("lineageId") or item.get("id")
    public_id = public_id_for(group, pinned)
    claim = claim_public_id(client, public_id, group, lineage_id=lineage, now=now)
    if previous_published is not None:
        try:
            before = story_public_id(previous_published, getattr(client, "tenant_id", None))
        except PublicIdError:
            before = None
        if before is not None and before != public_id:
            release_public_id(client, before, group)
    return Claimed(public_id, legacy_paths_of(claim))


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


# --------------------------------------------------------------------------------------------- the addresses a site had before it switched to id addresses

class PreSwitchRefused(ValueError):
    """The pre-switch addresses cannot be recorded: they are already (the set is frozen), or a Story has no claim yet."""


def record_pre_switch_addresses(flags: list[str]) -> None:
    """``papyrus system content record-pre-switch-addresses [--dry-run] [--json]``: once, at the switch to ``urls.storyAddress: "id"``, record the slug-only page
    of every published Story on its claim (Ryan, 2026-12-11), so the projector keeps serving it there with a canonical link to the id address. Writes unless
    --dry-run. Refused when any claim already carries pre-switch addresses (the set is frozen and never grows) and when a published Story has no claim."""
    from .graphql_authoring import create_authoring_client
    from .operator_errors import require_operator_lane
    from .options import resolve_mutation_apply
    from .projection.runtime import load_projector

    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "system content record-pre-switch-addresses")
    require_operator_lane("system content record-pre-switch-addresses", "PublicIdClaim and PublishedItem records", writing=apply)
    client, _ = create_authoring_client()
    try:
        report = run_record_pre_switch(client, load_projector(), apply=apply)
    except PreSwitchRefused as refusal:
        raise SystemExit(f"record-pre-switch-addresses\trefused\t{refusal}") from refusal
    if options.get("json"):
        print(json.dumps(report, indent=2, sort_keys=True))
        return
    print(f"pre-switch-addresses\t{'written' if apply else 'planned'}\t{len(report['stories'])} stories\t{report['pages']} pages")
    for story in report["stories"]:
        for tag, key in sorted(story["legacyPaths"].items()):
            print(f"pre-switch-addresses\tpage\t{story['publicId']}\t{tag}\t{key}")


def run_record_pre_switch(client, projector, *, apply: bool) -> dict[str, Any]:
    """Work out each published Story's slug-only page key with the site's own projector (``pre_switch_page_key``: its URL policy as it was with
    ``storyAddress: "slug"``), group them by claim, and write them: on the claim (the record) and on each published row's metadata (what the projection reads)."""
    from .projection.source import summary_from_row
    from .request_meter import sweep

    with sweep("public-id-claims"):
        rows = list(client.list_published_item_summaries())
    tenant = getattr(client, "tenant_id", None)
    by_claim: dict[str, dict[str, Any]] = {}
    for row in rows:
        summary = summary_from_row(row, tenant_id=tenant)
        keys = projector.pre_switch_page_key(summary) if hasattr(projector, "pre_switch_page_key") else None
        if not keys:
            continue   # not a Story the site addresses by id (a page, a wiki page): it keeps its one address
        legacy_key, id_key = keys
        if legacy_key.count("/") != id_key.count("/"):
            raise PreSwitchRefused(f"{legacy_key} is not at the depth of its id page {id_key}: this URL style is not supported for pre-switch pages")
        public_id = story_public_id(row, tenant)
        entry = by_claim.setdefault(public_id, {"publicId": public_id, "legacyPaths": {}, "rows": []})
        entry["legacyPaths"][summary.language or projector_language(projector)] = legacy_key
        entry["rows"].append(row)
    claims: dict[str, dict] = {}
    for public_id in by_claim:
        claim = client.get_record(CLAIM_MODEL, claim_id(client, public_id))
        if claim is None:
            raise PreSwitchRefused(f"the published Story with the public id {public_id} has no claim; run papyrus system content backfill-public-id-claims first")
        if legacy_paths_of(claim):
            raise PreSwitchRefused(f"the claim of {public_id} already has pre-switch addresses: they are recorded once, at the switch, and never grow")
        claims[public_id] = claim
    if apply:
        from .record_helpers import to_aws_json

        for public_id, entry in by_claim.items():
            client.update_record(CLAIM_MODEL, {"id": claim_id(client, public_id), LEGACY_PATHS_KEY: to_aws_json(entry["legacyPaths"])})
            for row in entry["rows"]:
                metadata = row.get("metadata")
                metadata = json.loads(metadata) if isinstance(metadata, str) and metadata.strip() else dict(metadata or {}) if isinstance(metadata, dict) else {}
                client.update_record("PublishedItem", {"id": row["id"], "metadata": to_aws_json({**metadata, LEGACY_PATHS_KEY: entry["legacyPaths"]})})
    stories = [{"publicId": public_id, "legacyPaths": entry["legacyPaths"]} for public_id, entry in sorted(by_claim.items())]
    return {"stories": stories, "pages": sum(len(story["legacyPaths"]) for story in stories), "written": apply}


def projector_language(projector) -> str:
    standard = getattr(projector, "standard", None)
    return getattr(getattr(standard, "identity", None), "language", None) or "en"
