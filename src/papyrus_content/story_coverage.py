"""The coverage lookup: what the newsroom has already published or is drafting about a lead (PPY-1ef7bb, epic PPY-f6ee88).

Ryan 2026-12-13: an agent pitched an angle that Machines on Machines already covered in "Vibe Journalism". The lookup runs before a pitch is committed and answers one
question, "what do we already have on this?", with a short ranked list of published Stories and active drafts. It is a different question from the recent-Reference trend scan
(which finds emerging leads); this checks one lead against the whole archive.

Three sources, each reported as checked or NOT CHECKED with its error. A source that could not run never reads as "no prior coverage":

* ``keyword``: the words of the lead against the Stories in the search document (``search_document.related``), published or not, any Section, any age.
* ``references``: the Stories that share a Reference with the lead through the Story-Reference links (``topic_stories.reference_links``). A Story lead shares its own cited
  References, a Reference or a URL in the corpus is itself the shared Reference, and free text has none, so the References that match its words (accepted, by the same keyword
  ranking) stand in and the evidence says so.
* ``topics``: the lead's summary vector placed into the latest stored cluster context (``topic_context.place``, the placement the pending pile already uses) and the published
  Stories linked to that cluster's members. A Reference has a stored summary vector, so a Story is placed by the Reference vectors it cites; free text is embedded with the model
  the summary vectors use (``lead_embedding``), and when it cannot be embedded the source is NOT CHECKED with the reason.

Pure functions here; ``mcp_coverage.StaffCoverage`` reads the site and calls them. Nothing scans a table and no model is called."""
from __future__ import annotations

import urllib.parse
from typing import Any, Mapping, Sequence

from .search_document.query import accepted_reference, listable_story
from .search_document.related import rank_by_words

KEYWORD, REFERENCES, TOPICS = "keyword", "references", "topics"
SOURCES = (KEYWORD, REFERENCES, TOPICS)
ARCHIVED = ("spiked", "retired")
MATCHED_SHOWN = 8   # the rarest matched words shown for one hit; the count says how many there were

NO_CONTEXT = ("No cluster context is stored for the publication yet, so topic clusters were not looked at. Run papyrus topics context (it needs a finished analysis; "
              "papyrus topics model starts one).")


def checked(found: int, **extra: Any) -> dict[str, Any]:
    return {"checked": True, "found": found, **extra}


def not_checked(error: str) -> dict[str, Any]:
    return {"checked": False, "error": " ".join(str(error).split())[:400]}


def same_address(left: str | None, right: str | None) -> bool:
    """Whether two addresses name the same page: scheme and fragment ignored, host case ignored, a trailing slash ignored."""
    def key(value: str | None):
        parts = urllib.parse.urlsplit(str(value or "").strip())
        return (parts.hostname or "").lower().removeprefix("www."), parts.path.rstrip("/"), parts.query
    return bool(left and right) and key(left) == key(right) and bool(key(left)[0])


def reference_for_url(reference_entries: Sequence[Mapping[str, Any]], url: str) -> Mapping[str, Any] | None:
    """The Reference entry whose source address is ``url``, or None."""
    return next((entry for entry in reference_entries if same_address(entry.get("sourceUri"), url)), None)


def keyword_evidence(story_entries: Sequence[Mapping[str, Any]], terms: Sequence[str], primary_language: str, exclude: set[str]) -> dict[str, dict[str, Any]]:
    """``{story lineage: evidence}`` for every listable Story that holds a word of the lead, with the share of the lead's weighted vocabulary it holds."""
    ranked = rank_by_words(story_entries, terms, lambda entry: listable_story(entry, primary_language) and entry.get("lineageId") not in exclude)
    return {str(row["entry"]["lineageId"]): {"source": KEYWORD, "share": round(row["score"], 3), "inTitleOrDek": row["inFields"], "matchedCount": len(row["matched"]),
                                            "matched": row["matched"][:MATCHED_SHOWN]} for row in ranked}


def matching_references(reference_entries: Sequence[Mapping[str, Any]], terms: Sequence[str], count: int) -> list[Mapping[str, Any]]:
    """The accepted References whose words best match free text: the ones whose Story links stand in for a lead that has no Reference of its own."""
    return [row["entry"] for row in rank_by_words(reference_entries, terms, accepted_reference)[:count]]


def reference_evidence(links: Mapping[str, Sequence[Mapping[str, Any]]], titles: Mapping[str, str], how: str, exclude: set[str]) -> dict[str, list[dict[str, Any]]]:
    """``{story lineage: [evidence]}`` from ``topic_stories.reference_links`` (``{reference lineage: [{"storyLineageId", "role"}]}``)."""
    found: dict[str, list[dict[str, Any]]] = {}
    for reference, rows in links.items():
        for row in rows:
            story = str(row["storyLineageId"])
            if story in exclude:
                continue
            found.setdefault(story, []).append({"source": REFERENCES, "referenceLineageId": reference, "referenceTitle": titles.get(reference), "role": row.get("role"), "how": how})
    return found


LEAD_TEXT = "lead text"   # the key of a free-text lead's vector in ``topic_evidence``; every other key is a Reference lineage id


def _via(key: str) -> dict[str, str]:
    return {"via": "the lead's text"} if key == LEAD_TEXT else {"via": f"Reference {key}", "referenceLineageId": key}


def topic_evidence(context: Mapping[str, Any], vectors: Mapping[str, Sequence[float]], exclude: set[str]) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Place each lead vector into the stored context's clusters; ``({story lineage: [evidence]}, [placement])``.

    A vector inside a cluster (``topic_context.place``: the nearest cluster whose reach the vector meets) brings that cluster's published Stories; one outside every cluster brings none
    and says so in its placement, which also names the nearest cluster. A vector whose dimension differs from the clusters' is refused (``ValueError``): a cosine over unequal
    lengths would silently place it wrong."""
    from .topic_context import place

    by_id = {int(topic["topicId"]): topic for topic in context["topics"]}
    found: dict[str, list[dict[str, Any]]] = {}
    placements: list[dict[str, Any]] = []
    for key, vector in vectors.items():
        wrong = next((len(topic["centre"]) for topic in context["topics"] if len(topic["centre"]) != len(vector)), None)
        if wrong is not None:
            raise ValueError(f"The lead's vector has {len(vector)} dimensions and the clusters' centres have {wrong}: they were not made with the same embedding model.")
        placed = place(vector, context["topics"])
        topic = by_id.get(placed["topicId"]) if placed["topicId"] is not None else None
        placements.append({**_via(key), "topicId": placed["topicId"], "label": topic["label"] if topic else None, "similarity": placed["similarity"], "inside": placed["inside"]})
        if topic is None or not placed["inside"]:
            continue
        for story in topic["stories"]:
            if story["storyLineageId"] in exclude:
                continue
            found.setdefault(str(story["storyLineageId"]), []).append({"source": TOPICS, "topicId": topic["topicId"], "label": topic["label"], "similarity": placed["similarity"], **_via(key)})
    return found, placements


def hit_row(lineage: str, entry: Mapping[str, Any] | None, state: Mapping[str, Any] | None, evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """One Story of the answer: what it is, what it covers (the dek, else the blurb) and the evidence for it. ``entry`` is the search document's, ``state`` the version read."""
    entry, state = entry or {}, state or {}
    stage, status = entry.get("stage") or state.get("stage"), entry.get("status") or state.get("status")
    published = status == "published" or bool(entry.get("publishedAt")) or bool(state.get("published"))
    stars = entry.get("starRating") if entry else state.get("stars")
    return {"lineageId": lineage, "title": entry.get("headline") or entry.get("title") or state.get("title"), "published": published, "stage": stage, "status": status, "stars": stars,
            "section": entry.get("section"), "type": entry.get("type"), "publishedAt": entry.get("publishedAt"), "updatedAt": entry.get("updatedAt") or state.get("lastChangedAt"),
            "covers": entry.get("dek") or entry.get("blurb") or entry.get("subtitle"), "evidence": evidence, "evidenceKinds": sorted({item["source"] for item in evidence}),
            "show": f"papyrus stories show {lineage}"}


def ranking_key(row: Mapping[str, Any]) -> tuple:
    """Most kinds of evidence first, then the most shared References, then the keyword share, then the stars; the lineage id makes the order stable."""
    shared = sum(1 for item in row["evidence"] if item["source"] == REFERENCES)
    share = max((item.get("share", 0.0) for item in row["evidence"] if item["source"] == KEYWORD), default=0.0)
    return (-len(row["evidenceKinds"]), -shared, -share, -(row.get("stars") or 0), str(row["lineageId"]))


def summary_line(count: int, sources: Mapping[str, Mapping[str, Any]]) -> str:
    """One sentence an agent reads first: how many Stories, and which sources were NOT CHECKED (never "no prior coverage" when one failed)."""
    missing = [name for name in SOURCES if not sources[name]["checked"]]
    found = f"{count} related Stor{'y' if count == 1 else 'ies'} found" if count else "No related Story found"
    if missing:
        return (f"{found} by the sources that ran. NOT CHECKED: {', '.join(missing)}. A source that was not checked says nothing about whether the newsroom has covered this; "
                "do not record no prior coverage.")
    return f"{found}; every source was checked." + ("" if count else " Nothing in the archive matched this lead through keywords, shared References or topic clusters.")
