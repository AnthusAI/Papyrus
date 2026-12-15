"""The story link and concept link operations: link and tag Stories under the newsroom's rules, with one official relation that the caller never chooses.

``actor`` is the signed-in person a write names; an argument can never supply it.
"""
from __future__ import annotations

from typing import Any


def link_stories(client, args: dict[str, Any], actor: str | None = None) -> dict:
    """Link a Story to other Stories for its See also block, then re-render the pages that changed. A Reference is linked with ``papyrus_link_story_reference``."""
    from .story_links import link_story_set, resolve_link_targets

    unknown = set(args) - {"story", "see_also_stories", "note", "dryRun"}
    if unknown:
        raise ValueError(f"Unknown argument(s) for papyrus_link_stories: {', '.join(sorted(unknown))}. There is no relation to choose.")
    targets = list(args.get("see_also_stories") or [])
    if not targets:
        raise ValueError("Give see_also_stories.")
    story, others = resolve_link_targets(client, args["story"], targets)
    rows = link_story_set(client, story, others, actor=actor, provenance="derived", note=args.get("note") or None, apply=not args.get("dryRun"))
    from .story_rerender import rerender_after_write, signed_in_request, tool_result

    lineage = story.get("lineageId") or story["id"]
    wrote = [row for row in rows if row["outcome"] == "write"]
    changed = [lineage, *(row["lineageId"] for row in wrote)] if wrote else []
    done = rerender_after_write(client, changed, enabled=not args.get("dryRun"), request=signed_in_request)
    return {"story": lineage, "dryRun": bool(args.get("dryRun")), "links": rows, **tool_result(done)}


def link_concepts(client, args: dict[str, Any], actor: str | None = None) -> dict:
    """Tag a Story or a Reference with accepted Concepts; a Story's changed page is re-rendered."""
    from .concept_tags import tag_with_concepts

    unknown = set(args) - {"target_kind", "target", "concepts", "note", "dryRun"}
    if unknown:
        raise ValueError(f"Unknown argument(s) for papyrus_link_concepts: {', '.join(sorted(unknown))}. There is no relation or state to choose.")
    result = tag_with_concepts(client, args["target_kind"], args["target"], list(args["concepts"]), actor=actor, provenance="derived", note=args.get("note") or None,
                               apply=not args.get("dryRun"))
    if args["target_kind"] != "story":   # a Reference has no public page: nothing to re-render
        return result
    from .story_rerender import rerender_after_write, signed_in_request, tool_result

    wrote = any(row["outcome"] == "write" for row in result["concepts"])
    return {**result, **tool_result(rerender_after_write(client, [result["target"]] if wrote else [], enabled=not args.get("dryRun"), request=signed_in_request))}
