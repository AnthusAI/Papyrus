"""The Sections an X news monitor searches for, read from the site's own curation (PPY-596f35).

Run by the router function (it holds the site's IAM access; the collector does not), as the ``x-news-sections`` task. For each enabled Section: its title and short title, the
names and aliases of its accepted core concepts, and how many References it took in over the last ``countDays`` days, read as one index query for the Section
(``topic_scope.read_scope``), never a scan. Nothing about a subject is in code: every term comes from the Section's own records, so the query follows the Section as editors
and the automatic curation change it.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from ..entity_labels.lookup import current_nodes
from ..reference_section import sections_of
from ..section_concepts import REJECTED, concept_label, core_concepts
from ..topic_scope import read_scope
from .bookmark_monitor import BookmarkBinding


def section_terms(section: dict, nodes: dict[str, dict]) -> list[str]:
    terms = [str(section.get("shortTitle") or "").strip()]
    for entry in core_concepts(section):
        node = nodes.get(entry["conceptLineageId"])
        if node and node.get("status") != REJECTED:
            terms += [concept_label(node), *[str(a) for a in node.get("aliases") or []]]
    return [t for t in dict.fromkeys(terms) if t]


def read_sections(client, corpus_id: str, *, section_ids, count_days: int, now: datetime) -> list[dict]:
    wanted = set(section_ids) if section_ids else None
    first, last = (now - timedelta(days=count_days)).date().isoformat(), now.date().isoformat()
    found = []
    for section in sorted((s for s in sections_of(client) if s.get("enabled") is True and (wanted is None or str(s["id"]) in wanted)),
                          key=lambda s: (int(s.get("sortOrder") or 0), str(s["id"]))):
        concepts = [e["conceptLineageId"] for e in core_concepts(section)]
        rows = read_scope(client, corpus_id=corpus_id, section_id=str(section["id"]), from_day=first, to_day=last)
        found.append({"sectionId": str(section["id"]), "title": str(section.get("title") or section["id"]),
                      "terms": section_terms(section, current_nodes(client, concepts) if concepts else {}), "recentReferences": len(rows)})
    return found


def run_x_news_sections(event, config: str, make_client) -> dict:
    """The router's ``x-news-sections`` task: ``{"task", "monitorId", "sectionIds", "countDays", "observedAt"}``; the binding comes from the stack's own configuration."""
    monitor_id = event.get("monitorId")
    raw = (json.loads(config) or {}).get(monitor_id)
    if not isinstance(raw, dict):
        raise ValueError("X news Sections are not configured for this monitor.")
    binding = BookmarkBinding(monitor_id=monitor_id, **raw["binding"])
    if binding.source != "x-news":
        raise ValueError("This monitor is not an X news monitor.")
    days = event.get("countDays")
    if type(days) is not int or not 1 <= days <= 3650:
        raise ValueError("countDays must be a number of days.")
    return {"sections": read_sections(make_client(binding.endpoint, binding.tenant_id), binding.corpus_id, section_ids=event.get("sectionIds"), count_days=days,
                                      now=datetime.fromisoformat(event["observedAt"]).astimezone(timezone.utc))}
