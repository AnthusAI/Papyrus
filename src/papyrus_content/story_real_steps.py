"""The real checklist steps a procedure's run records for a Story it makes from a finding (Distinctive Mark's TTAB rulings, PPY-50d5d6).

A Story a monitor's finding starts has no editor to give it a research direction and no reporter to hand in a packet, but its checklist still asks for the
direction, the research and the outline, and the agreed design never lets an agent mark a step not applicable. So the run that makes the Story records
each of them as the records the step reads: the direction as the Assignment's instructions, the research as a research packet on that Assignment (the opinion
it read as its source), and the outline as a saved version marked as the outline. Nothing here is a new kind of record: it is the Assignment, the research
packet and the outline marker the console and ``papyrus assignments`` already write.

``stories_citing_source`` is the dedupe: the stories already linked to a Reference, read through the index of links by Reference, so a decision that already
has a Story is never made into a second one."""
from __future__ import annotations

import contextlib
import io
import json
from typing import Any


def stories_citing_source(client, reference: str) -> list[dict[str, Any]]:
    """Every Story linked to the Reference (by its record id or lineage id), with the role it links it by: one indexed read."""
    from .story_reporting import current_reference, stories_based_on_reference

    row = current_reference(client, reference)
    if row is None:
        return []
    return stories_based_on_reference(client, row.get("lineageId") or row["id"])


def open_assignment(client, lineage: str, *, direction: str, actor: str, title: str = "", corpus_key: str = "") -> dict[str, Any]:
    """The Assignment a Story's direction step reads: its instructions are the direction, and it works on this Story (no new Story is made)."""
    from .assignments_workflow import create_research_assignment
    from .story_reporting import latest_story_version

    direction = (direction or "").strip()
    if not direction:
        raise ValueError("An Assignment needs its direction: say what the Story is to find out.")
    story = latest_story_version(client, lineage)
    options = {"title": (title or story.get("title") or lineage).strip(), "content-item": lineage, "direction": direction, "instructions": direction,
               "actor-label": actor, "section": story.get("section") or None, "research-mode": "source_discovery", "corpus-key": corpus_key}
    with contextlib.redirect_stdout(io.StringIO()):   # the command line's summary lines are not a tool's answer
        result = create_research_assignment(client, {key: value for key, value in options.items() if value})
    return {"assignmentId": result["assignmentId"], "story": lineage}


def record_research(client, assignment_id: str, *, summary: str, sources: list[dict[str, Any]], actor: str) -> dict[str, Any]:
    """The research packet a Story's research step reads: what the run found, and the sources it read (each ``{url, title}``), as the Assignment's packet."""
    from .assignments_workflow import apply_research_packet

    summary = (summary or "").strip()
    sources = [{"url": str(source["url"]), "title": str(source.get("title") or source["url"])} for source in sources or [] if source.get("url")]
    if not summary or not sources:
        raise ValueError("Research needs what was found (summary) and at least one source read.")
    packet = {"summary": summary, "sourceSnapshots": sources, "proposedReferences": [{"url": source["url"], "title": source["title"]} for source in sources],
              "research_mode": "source_discovery"}
    with contextlib.redirect_stdout(io.StringIO()):
        result = apply_research_packet(client, {"assignment": assignment_id, "research-json": json.dumps(packet), "actor-label": actor})
    return {"assignmentId": assignment_id, "messageId": result["messageId"]}


def save_outline(client, lineage: str, *, body_markus: str, reason: str, actor: str) -> dict[str, Any]:
    """The outline step's record: a saved version of the Story holding the outline, marked as the outline. A version saved after it is the draft."""
    from .story_reporting import latest_story_version, mark_story_outline, save_story_version

    latest = latest_story_version(client, lineage)
    metadata = latest.get("metadata")
    metadata = json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})
    record = save_story_version(client, lineage, front_matter_yaml=metadata.get("frontMatterYaml") or None, body_markus=body_markus, actor=actor,
                                change_reason=reason or "Outline")
    mark_story_outline(client, record, actor=actor)
    return {"versionId": record["id"], "versionNumber": record["versionNumber"], "story": lineage}
