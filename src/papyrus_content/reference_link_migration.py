"""One-time migration of story-to-Reference ``see_also`` links into the one Reference link (epic PPY-dd24cc, Ryan 2026-12-14).

A Reference is now tied to a Story by one relation, the ``uses_evidence`` link that ``papyrus stories references link`` writes (its ``role`` is an optional label), and the
Story's Related findings rail shows every Reference linked that way. The older story-to-Reference ``see_also`` relation (kind ``item.reference-link``, written by
``papyrus_link_stories`` with ``see_also_references``) is retired as a hard break: nothing writes it and nothing reads it. This command moves the ones that exist:

1. each current ``see_also`` edge from a Story to a Reference becomes the same pair's ``uses_evidence`` link with the role ``see_also``, with the note, who added it and
   when it was added carried over. A pair that already has a current evidence link (cited, consulted, based on, or any role) keeps it as it is: its role is never replaced;
2. the old edge is then retired (``superseded``, its state keys moved so no reader of ``...#current`` sees it, who and when recorded). Nothing is deleted.

Cited and consulted links need no change: they are already the one relation, and the rail now shows them. The pages show them after the site is projected again
(``papyrus system pages project --reconcile``, dry run first), which this command does not do for you; it reports the Stories whose rail changes so the count is known first.

The old edges are found by the reference-link feed index (``semanticRelationsByNewsroomFeedAndCreatedAt``), the evidence links by the story-reference feed: index reads, no
scan. Idempotent and resumable: a retired edge is no longer found, and a pair whose link was written before a crash only has its old edge retired. A dry run is the default.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from typing import Any

from .options import parse_options
from .publishing import utc_now_iso

ACTOR = "reference-link-migration"
LEGACY_ROLE = "see_also"
STORY_REFERENCE_FEED = "story-references"   # the feed key link_reference_to_story writes on every evidence link


def _metadata(row: dict[str, Any]) -> dict[str, Any]:
    value = row.get("metadata")
    if isinstance(value, str) and value:
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def legacy_edges(client) -> list[dict[str, Any]]:
    """The current story-to-Reference ``see_also`` edges: one paginated read of the reference-link feed (every concept tag and Reference link is in it), filtered to the retired kind."""
    from .reference_links import ITEM_REFERENCE_LINK_KIND, REFERENCE_LINK_FEED_KEY, SEE_ALSO
    from .tenant_knowledge_keys import global_key

    rows = client.list_by_index("semanticRelationsByNewsroomFeedAndCreatedAt", global_key(REFERENCE_LINK_FEED_KEY))
    return sorted((row for row in rows if row.get("predicate") == SEE_ALSO and row.get("subjectKind") == "item" and row.get("objectKind") == "reference"
                   and row.get("relationState") == "current" and _metadata(row).get("kind") == ITEM_REFERENCE_LINK_KIND), key=lambda row: str(row["id"]))


def evidence_roles(client) -> Counter:
    """How many evidence links (the reporting trail and the links of this epic) hold each role, read by the story-reference feed index. ``-`` is a link with no role."""
    from .story_reporting import STORY_REFERENCE_PREDICATE

    counts: Counter = Counter()
    for row in client.list_by_index("semanticRelationsByNewsroomFeedAndCreatedAt", STORY_REFERENCE_FEED):
        if row.get("predicate") == STORY_REFERENCE_PREDICATE and row.get("objectKind") == "reference" and row.get("relationState") == "current":
            counts[_metadata(row).get("role") or "-"] += 1
    return counts


def plan(client, edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per old edge: what the migration would do. ``action``: ``link`` (write the evidence link, then retire), ``retire`` (an evidence link is already current: retire only),
    ``missing`` (the Reference cannot be read: left as it is)."""
    from .story_reporting import current_reference, story_reference_relation_id

    rows = []
    for edge in edges:
        lineage, reference = str(edge.get("subjectLineageId") or ""), current_reference(client, str(edge.get("objectId") or edge.get("objectLineageId") or ""))
        if reference is None or not lineage:
            rows.append({"relationId": edge["id"], "story": lineage, "reference": edge.get("objectLineageId"), "action": "missing"})
            continue
        existing = client.get_record("SemanticRelation", story_reference_relation_id(lineage, reference.get("lineageId") or reference["id"]))
        rows.append({"relationId": edge["id"], "story": lineage, "reference": reference.get("lineageId") or reference["id"], "referenceId": reference["id"],
                     "action": "retire" if existing and existing.get("relationState") == "current" else "link", "edge": edge})
    return rows


def apply(client, rows: list[dict[str, Any]]) -> dict[str, int]:
    from .reference_links import retract_relation
    from .story_reporting import link_reference_to_story

    done = {"linked": 0, "retired": 0, "failed": 0}
    for row in rows:
        if row["action"] == "missing":
            continue
        edge, meta = row["edge"], _metadata(row["edge"])
        try:
            if row["action"] == "link":
                link_reference_to_story(client, row["story"], row["referenceId"], role=LEGACY_ROLE, actor=str(meta.get("addedBy") or ACTOR), note=meta.get("note") or None,
                                        now=str(meta.get("addedAt") or utc_now_iso()))
                done["linked"] += 1
            if retract_relation(client, edge, actor=ACTOR)["outcome"] == "retracted":
                done["retired"] += 1
        except Exception as error:  # noqa: BLE001 - one edge that cannot move is reported, and the rest still move
            done["failed"] += 1
            print(f"reference-links\tfailed\t{row['relationId']}\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)
    return done


def report_of(rows: list[dict[str, Any]], roles: Counter) -> dict[str, Any]:
    return {"seeAlsoEdges": len(rows), "toLink": sum(1 for row in rows if row["action"] == "link"), "alreadyLinked": sum(1 for row in rows if row["action"] == "retire"),
            "referenceMissing": sum(1 for row in rows if row["action"] == "missing"),
            "stories": len({row["story"] for row in rows if row["action"] != "missing"}), "evidenceLinksByRole": dict(sorted(roles.items()))}


def migrate_reference_links(flags: list[str]) -> None:
    """``papyrus system content migrate-reference-links [--apply] [--json]``: a dry run unless ``--apply`` is given."""
    from .graphql_authoring import create_authoring_client
    from .operator_errors import require_operator_lane
    from .request_meter import sweep

    options = parse_options(flags)
    write = bool(options.get("apply"))
    require_operator_lane("system content migrate-reference-links", "the Stories' Reference links", writing=write)
    client, _ = create_authoring_client()
    with sweep("reference-link-migration"):   # a one-time pass over the reference-link feed: not a request-budgeted command
        rows = plan(client, legacy_edges(client))
        report = report_of(rows, evidence_roles(client))
    if options.get("json"):
        print(json.dumps(report, sort_keys=True))
    else:
        print(f"reference-links\t{'applying' if write else 'dry run'}\t{report['seeAlsoEdges']} see-also edges\t{report['toLink']} to link\t{report['alreadyLinked']} already linked\t"
              f"{report['referenceMissing']} reference missing\t{report['stories']} stories")
        print("reference-links\tevidence-links\t" + ("\t".join(f"{role} {count}" for role, count in report["evidenceLinksByRole"].items()) or "none"))
    if write:
        with sweep("reference-link-migration"):
            outcome = apply(client, rows)
        print(f"reference-links\tapplied\t{outcome['linked']} linked\t{outcome['retired']} retired\t{outcome['failed']} failed")
        print("reference-links\tnext\tproject the site again so every rail shows its links: papyrus system pages project --reconcile --dry-run, then without --dry-run")
        if outcome["failed"]:
            raise SystemExit(1)
    else:
        print("reference-links\tdry run\tnothing written; rerun with --apply to link these References")
