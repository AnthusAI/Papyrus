"""Change the stored Story type of a site's published Stories in some sections, without a new version and without moving a page.

A site that adds a Story type (Shipped's ``release``, ship-500224) has published Stories that are that type in all but name. Saving a new version
with the new type and publishing it would run every Story through the publish gates again (a person's rating, a person's approval), for a change
to one field that the site's own configuration says moves no page. This module plans, and on request applies, that change in place, the way
``section_migration`` does for sections.

    python -m papyrus_content.type_migration plan --site shipped --from article --to release --section open-weights --section decisions \\
        --static web [--plan-out plan.json]
    python -m papyrus_content.type_migration apply --plan plan.json --confirm-site shipped --yes   # writes; see below

**``plan`` never writes.** It reads only indexes: each section's published rows (the PublishedItem section index), then each of those Stories'
versions (the Item lineage index). A row changes when its type is ``--from``. The Story's current version, its draft and every published row change;
a superseded version keeps the type it had, as history. A change is **safe** only when the Story's page, listing and feed facts are the same under
the site's ``projection.json`` (``--static``) before and after; a plan with an unsafe change is ``blocked`` and is never applied. ``--to`` must be one
of the site's Story types there.

**``apply`` writes** one update per row (``type`` and ``typeStatus``, with the row's own ``updatedAt`` sent back so no Story looks freshly edited),
only for a plan that was checked against a configuration and has no blocked change, only with ``--confirm-site`` naming the plan's site and ``--yes``.
Running it again changes nothing, and the same command with ``--from`` and ``--to`` swapped undoes it. Pages show the new type when they are
projected again (a site's deploy re-projects them).
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .content_item_lifecycle import is_story_item_type

HISTORY = "superseded"
PUBLISHED_STATUS = "published"


def _status_part(row: Mapping[str, Any]) -> str:
    stored = str(row.get("typeStatus") or "")
    return stored.rsplit("#", 1)[1] if "#" in stored else str(row.get("status") or "")


def url_facts(row: Mapping[str, Any], item_type: str, settings, policy) -> list | None:
    """Where a Story's page lives and how it is listed under ``settings`` when its type is ``item_type``; ``["no page"]`` when the site projects none."""
    from .projection.source import summary_from_row
    from .projection.standard.entries import entry_for_summary

    try:
        summary = summary_from_row({**row, "type": item_type})
    except ValueError:
        return None
    entry = entry_for_summary(summary, settings, policy)
    if entry is None:
        return ["no page"]
    return [entry.key, entry.section.name if entry.section else None, entry.listed, entry.feed_eligible, entry.in_sitemap]


def plan_for(
    *,
    site: str,
    from_type: str,
    to_type: str,
    sections: list[str],
    published: Iterable[Mapping[str, Any]],
    versions: Mapping[str, list[Mapping[str, Any]]],
    settings=None,
    offered_types: tuple[str, ...] = (),
) -> dict[str, Any]:
    """The plan for one site. ``published`` are the section index's rows; ``versions`` maps each Story's lineage to its Item rows."""
    from .projection.standard.urls import UrlPolicy

    problems = []
    if not (is_story_item_type(from_type) and is_story_item_type(to_type)) or from_type == to_type:
        problems.append(f"--from {from_type!r} and --to {to_type!r} must be two different Story types")
    if offered_types and to_type not in offered_types:
        problems.append(f"--to {to_type!r} is not one of the site's Story types ({', '.join(offered_types)})")
    policy = UrlPolicy(settings) if settings is not None else None
    changes: list[dict[str, Any]] = []
    kept = collections.Counter()
    stories: dict[str, dict[str, Any]] = {}
    for row in published:
        if str(row.get("section") or "") not in sections:
            continue
        lineage = str(row.get("itemLineageId") or "")
        if row.get("type") != from_type:
            kept[f"published {row.get('type')}"] += 1
            continue
        stories.setdefault(lineage, {"lineageId": lineage, "slug": row.get("slug"), "section": row.get("section"), "published": [], "versions": []})["published"].append(row)
    for lineage, story in sorted(stories.items()):
        for version in versions.get(lineage, []):
            if version.get("type") != from_type:
                continue
            if version.get("versionState") == HISTORY:
                kept["superseded version left as history"] += 1
                continue
            story["versions"].append(version)
        live = story["published"][0]
        before = url_facts(live, from_type, settings, policy) if policy else None
        after = url_facts(live, to_type, settings, policy) if policy else None
        safe = (before == after) if policy else None
        for model, rows in (("PublishedItem", story["published"]), ("Item", story["versions"])):
            for row in rows:
                changes.append({"model": model, "id": row["id"], "lineageId": lineage, "slug": story["slug"], "section": story["section"],
                                "state": row.get("versionState") or row.get("status") or "", "from": from_type, "to": to_type,
                                "typeStatusTo": f"{to_type}#{_status_part(row)}", "urlBefore": before, "urlAfter": after, "safe": safe})
    blocked = [change for change in changes if change["safe"] is False]
    return {
        "site": site,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "from": from_type,
        "to": to_type,
        "sections": sections,
        "checkedAgainstConfiguration": settings is not None,
        "stories": len(stories),
        "storiesBySection": dict(sorted(collections.Counter(story["section"] for story in stories.values()).items())),
        "rowsByModel": dict(sorted(collections.Counter(change["model"] for change in changes).items())),
        "kept": dict(sorted(kept.items())),
        "changes": changes,
        "blocked": len(blocked),
        "problems": problems,
        "ok": not blocked and not problems,
    }


def render(plan: Mapping[str, Any]) -> str:
    lines = [f"type migration for {plan['site']}: {plan['from']} -> {plan['to']} in {', '.join(plan['sections'])} (dry run: nothing is written)",
             f"stories to change: {plan['stories']} {json.dumps(plan['storiesBySection'])}",
             f"rows to update: {json.dumps(plan['rowsByModel'])}",
             f"kept as they are: {json.dumps(plan['kept'])}",
             "checked against the site's configuration: " + ("yes" if plan["checkedAgainstConfiguration"] else "no (pass --static)"),
             f"blocked (a page would move): {plan['blocked']}"]
    lines += [f"problem: {problem}" for problem in plan["problems"]]
    for change in plan["changes"]:
        if change["safe"] is False:
            lines.append(f"blocked: {change['slug']} {change['urlBefore']} -> {change['urlAfter']}")
    return "\n".join(lines)


def read_site(client, sections: list[str]) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """The published rows of the sections and the versions of each of their Stories, through indexes only (never a whole table)."""
    from .tenancy import tenant_scoped_value

    tenant = getattr(client, "tenant_id", None)
    published: list[dict[str, Any]] = []
    for section in sections:
        published += client.list_by_index("publishedItemsBySectionStatus", tenant_scoped_value(tenant, f"{section}#{PUBLISHED_STATUS}"))
    lineages = sorted({str(row.get("itemLineageId")) for row in published if row.get("itemLineageId")})
    return published, {lineage: client.list_by_index("itemsByLineageAndVersion", lineage) for lineage in lineages}


def apply_plan(plan: Mapping[str, Any], client) -> int:
    """Write the plan's changes through ``client`` (an authoring client); returns the number of rows updated. A row already of the new type is left alone."""
    if plan.get("blocked") or plan.get("problems") or not plan.get("ok"):
        raise SystemExit("the plan has blocked changes or problems; nothing is applied")
    if not plan.get("checkedAgainstConfiguration"):
        raise SystemExit("the plan was not checked against a projection.json (plan with --static); nothing is applied")
    written = 0
    for change in plan["changes"]:
        stored = client.get_record(change["model"], change["id"])
        if stored is None or stored.get("type") != change["from"]:
            continue
        client.update_record(change["model"], {"id": change["id"], "type": change["to"], "typeStatus": change["typeStatusTo"], "updatedAt": stored.get("updatedAt")})
        written += 1
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="type_migration", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="list what would change and check that no page moves (never writes)")
    plan.add_argument("--site", required=True)
    plan.add_argument("--from", dest="from_type", required=True)
    plan.add_argument("--to", dest="to_type", required=True)
    plan.add_argument("--section", dest="sections", action="append", required=True, help="a section whose published Stories change; repeat for more")
    plan.add_argument("--static", type=Path, help="the web directory whose projection.json the site runs: checks that no page moves")
    plan.add_argument("--plan-out", type=Path, help="save the plan as JSON")
    apply = commands.add_parser("apply", help="write a saved plan (changes data)")
    apply.add_argument("--plan", required=True, type=Path)
    apply.add_argument("--confirm-site", required=True)
    apply.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    from .graphql_authoring import create_authoring_client

    if args.command == "plan":
        client, _claims = create_authoring_client()
        published, versions = read_site(client, args.sections)
        settings, offered = None, ()
        if args.static:
            from .projection.standard.config import standard_settings_from_mapping
            from .story_types import offered_story_types

            settings = standard_settings_from_mapping(json.loads((args.static / "projection.json").read_text(encoding="utf-8")))
            offered = offered_story_types(args.static)
        result = plan_for(site=args.site, from_type=args.from_type, to_type=args.to_type, sections=args.sections, published=published,
                          versions=versions, settings=settings, offered_types=offered)
        if args.plan_out:
            args.plan_out.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        print(render(result))
        return 0 if result["ok"] else 1
    saved = json.loads(args.plan.read_text(encoding="utf-8"))
    if saved["site"] != args.confirm_site:
        raise SystemExit(f"the plan is for {saved['site']!r}, not {args.confirm_site!r}")
    if not args.yes:
        print(f"dry run: would update {len(saved['changes'])} rows of {saved['site']}; pass --yes to write")
        return 0
    client, _claims = create_authoring_client()
    print(f"updated {apply_plan(saved, client)} rows of {saved['site']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
