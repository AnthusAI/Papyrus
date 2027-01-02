"""The day's story leads as one file the hosted tool and the command line read (``papyrus ideas leads list | show``, PPY-92e946).

Building them (the router calls the unit a pack; Ryan renamed it a story lead on 2026-12-12) reads the whole publication (minutes on Machines on Machines), far past the hosted tools function's 25 seconds, so the router's
``story-leads`` task (``monitoring_stories.write_story_leads``) builds them once a day and writes them to the site's storage bucket under ``ideas/leads/current.json``, and a read is one object. It is written only when
the leads change (``content_hash`` is kept as object metadata and checked first), so the file says which plan run produced the leads it holds and when, and an unchanged
day leaves it alone. A lead held back because an idea already covers its anchor and nothing new arrived is in the file too, marked ``covered``: the list says what is
detected, not only what is offered for drafting. Dedicated stacks only: a shared stack's tenants would need one file each (``Unavailable`` says so).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

from .context_packs import Pack, last_idea_on

PREFIX = "ideas/leads/"
KEY = f"{PREFIX}current.json"
VERSION = 1
HASH_METADATA = "contenthash"
SUMMARY_CHARACTERS = 400


def lead_id_of(pack_id: str) -> str:
    """The id a person sees: the router's ``pack-<digest>`` as ``lead-<digest>``."""
    return "lead-" + pack_id.removeprefix("pack-")


def idea_cover(pack: Pack, ideas: Sequence[Any], *, held_back: bool) -> dict[str, Any]:
    """Whether an idea already covers the lead's anchor: ``{"covered": False}``, or the idea's story id and state and whether this lead brings new evidence for it."""
    last = last_idea_on(pack.anchor, ideas)
    if last is None:
        return {"covered": False}
    idea = last[0]
    return {"covered": True, "storyId": idea.story_id, "state": idea.state, "newEvidence": not held_back}


def lead_entry(pack: Pack, ideas: Sequence[Any], *, held_back: bool) -> dict[str, Any]:
    signal = pack.signal
    references = [
        {"handle": row["handle"], "title": row.get("title"), "url": row.get("url"), "published": row.get("published"), "status": row.get("status"),
         "summary": str(row.get("summary") or "")[:SUMMARY_CHARACTERS], **({"note": row["note"]} if row.get("note") else {})}
        for row in pack.references
    ]
    return {
        "leadId": lead_id_of(pack.pack_id), "signal": signal["type"], "anchor": signal["anchor"],
        "window": {"days": signal.get("windowDays"), "count": signal.get("count"), "expected": signal.get("expected")},
        "correctedPValue": signal.get("correctedPValue"), "surprise": signal.get("surprise"), "dateBasis": signal.get("dateBasis"),
        **({"emerging": True} if signal.get("emerging") else {}),
        "concepts": [row.get("name") for row in pack.concepts if row.get("name")],
        "references": references, "acceptedReferences": len(pack.accepted_lineage_ids), "messages": len(pack.messages),
        "idea": idea_cover(pack, ideas, held_back=held_back),
    }


def lead_entries(offered: Iterable[Pack], held_back: Iterable[Pack], ideas: Sequence[Any]) -> list[dict[str, Any]]:
    return [*(lead_entry(pack, ideas, held_back=False) for pack in offered), *(lead_entry(pack, ideas, held_back=True) for pack in held_back)]


def content_hash(leads: Sequence[Mapping[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(leads, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def document(leads: Sequence[Mapping[str, Any]], *, site: str, plan_id: str, produced_at: datetime) -> dict[str, Any]:
    return {"version": VERSION, "site": site, "planId": plan_id, "producedAt": produced_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "contentHash": content_hash(leads), "leads": list(leads)}


def publish(s3: Any, bucket: str, doc: Mapping[str, Any]) -> str:
    """Write the file unless the leads in it are the ones already there: ``"written"`` or ``"unchanged"``.

    The router may read and write the object but not list the bucket, and S3 answers 403, not 404, about a missing object to a caller that cannot list. So a 403 means
    "nothing there that I can see", like a 404, and the put decides: it is the call that fails, and is raised, when the bucket is gone or the grant is missing."""
    try:
        head = s3.head_object(Bucket=bucket, Key=KEY)
        if (head.get("Metadata") or {}).get(HASH_METADATA) == doc["contentHash"]:
            return "unchanged"
    except Exception as error:   # noqa: BLE001 - a missing object is the normal first write
        if not any(word in str(error) for word in ("404", "403", "NotFound", "NoSuchKey")):
            raise
    s3.put_object(Bucket=bucket, Key=KEY, Body=json.dumps(doc, ensure_ascii=False, sort_keys=True).encode("utf-8"), ContentType="application/json",
                  Metadata={HASH_METADATA: str(doc["contentHash"])})
    return "written"


def read(s3: Any, bucket: str) -> dict[str, Any] | None:
    """The stored file, or None when no plan has written one yet."""
    try:
        answer = s3.get_object(Bucket=bucket, Key=KEY)
    except Exception as error:   # noqa: BLE001
        if "NoSuchKey" in str(error) or "404" in str(error) or "NotFound" in str(error):
            return None
        raise
    return json.loads(answer["Body"].read())
