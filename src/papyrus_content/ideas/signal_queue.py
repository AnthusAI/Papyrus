"""The signal queue of one publication's run: the one read pass, the lookups the packs need, the packs, and the single items, in one ordered queue (epic
PPY-2e9064, tickets PPY-787361 and PPY-022025; design docs/idea-context-packs.md sections 4 and 5).

``prepare_signal_run`` reads the publication once (``load_signal_inputs``), loads what the pure pack builders are asked for (``load_pack_lookups``),
builds the packs, keeps only the signals the publication asked for, holds back every pack whose anchor an idea already covers without new evidence
(``suppress_repeats``) and ranks the rest. ``SignalRun.queue(candidates)`` then scores the single-item candidates (``score_items``) and merges both into
the one queue ``ordered_queue`` defines; ``monitor_stories.draft_monitor_stories`` walks that queue, sending a pack to ``draft_pack_ideas`` and an item to
the single-item path.

The lookups:

* ``concepts``: every accepted, current SemanticNode, keyed by its lineage id and its id, with the name, kind, description and hashtag
  (``knowledge_snapshot.keys.concept_hashtag``); ``concept_nodes`` maps a hashtag to its row, so ``draft_pack_ideas`` can link a cited concept.
* ``summaries``: a Reference's summary, read only for the References a pack (or a single idea) shows. The first that exists of: the text of the
  ``reference_summary_<N>_tokens`` Message linked to the Reference (the highest token budget, the newest); ``attachment_summary(lineage)`` when the caller can
  read the metadata attachment (the router has no storage grant, so it passes none); the ``curation`` attachment's ``metadata.summary.text``; the
  ``preview`` attachment's ``metadata.description`` when it is more than the title. The last two are database rows, not storage, and are the chain the
  vector index uses (``vector_index._fallback_summary_payload``). A Reference with none has an empty summary, and a pack never writes from titles (it is
  skipped as ``nothing_to_add``).
* ``vector_provider``: the vector index provider the router run holds when the publication has a ``vectorIndexArn`` (``monitoring_vectors.vector_provider_for``);
  without one the hub signal still runs on edges and concepts and the cluster signal is skipped with a logged reason.
* ``mission``, ``policy`` and ``allowed_sections``: from the same context ``load_context`` gives the single-item path.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..knowledge_snapshot.keys import concept_hashtag
from .context_packs import ConceptInfo, Pack, PackLookups, build_packs, rank_packs, suppress_repeats
from .item_signals import QueueEntry, ordered_queue, score_items
from .monitor_stories import MonitoredItem
from .signal_inputs import SignalInputs, SignalsCutShort, index_rows, load_signal_inputs

SUMMARY_PREDICATE = re.compile(r"^reference_summary_(\d+)_tokens$")
SUMMARY_MESSAGE_KINDS = (None, "", "reference_summary")
ACCEPTED_NODE = "accepted"
CURRENT = "current"   # the loaders of the knowledge snapshot name it too; they are not imported here because they pull in pydantic, which the router zip does not carry
AttachmentSummary = Callable[[str], str]


class ReferenceSummaries(Mapping):
    """Summaries by Reference lineage id, each read the first time a pack asks for it (a Reference no pack shows is never read)."""

    def __init__(self, client: Any, attachment_summary: AttachmentSummary | None = None, titles: Mapping[str, str] | None = None) -> None:
        self.client = client
        self.attachment_summary = attachment_summary
        self.titles = titles or {}
        self.found: dict[str, str] = {}
        self.attachment_error: str | None = None

    def __getitem__(self, lineage_id: str) -> str:
        if lineage_id not in self.found:
            self.found[lineage_id] = self.read(lineage_id)
        return self.found[lineage_id]

    def __iter__(self) -> Iterator[str]:
        return iter(self.found)

    def __len__(self) -> int:
        return len(self.found)

    def get(self, lineage_id: str, default: Any = "") -> Any:
        return self[lineage_id] or default

    def read(self, lineage_id: str) -> str:
        return self.from_message(lineage_id) or (self.attachment_summary(lineage_id) if self.attachment_summary else "") or self.from_attachments(lineage_id)

    def from_attachments(self, lineage_id: str) -> str:
        """The curation attachment's summary, else the preview attachment's description (when it is more than the title). Database rows only; a role that
        cannot read them is noted once in ``attachment_error`` and the chain ends empty."""
        lister = getattr(self.client, "list_reference_attachments_by_lineage", None)
        if lister is None or self.attachment_error:
            return ""
        try:
            attachments = [row for row in lister(lineage_id) if row.get("status") != "deleted"]
        except Exception as error:  # noqa: BLE001 - no grant is "no summary", noted once
            self.attachment_error = type(error).__name__
            return ""
        for attachment in attachments:
            if attachment.get("role") == "curation":
                summary = attachment_metadata(attachment).get("summary")
                text = " ".join(str(summary.get("text") or "").split()) if isinstance(summary, dict) else ""
                if text:
                    return text
        title = " ".join(str(self.titles.get(lineage_id) or "").split()).casefold()
        for attachment in attachments:
            if attachment.get("role") == "preview":
                description = " ".join(str(attachment_metadata(attachment).get("description") or "").split())
                if description and description.casefold() != title:
                    return description
        return ""

    def from_message(self, lineage_id: str) -> str:
        relations = self.client.list_semantic_relations_by_object_state(f"reference#{lineage_id}#current")
        candidates = []
        for relation in relations:
            match = SUMMARY_PREDICATE.match(str(relation.get("relationTypeKey") or relation.get("predicate") or ""))
            if match and relation.get("subjectKind") == "message" and relation.get("subjectId") and relation.get("relationState", "current") == "current":
                candidates.append((int(match.group(1)), str(relation.get("createdAt") or ""), str(relation["subjectId"])))
        for _, _, message_id in sorted(candidates, reverse=True):
            message = self.client.get_record("Message", message_id) or {}
            summary = " ".join(str(message.get("summary") or "").split())
            if summary and message.get("messageKind") in SUMMARY_MESSAGE_KINDS and message.get("status") in (None, "", "active"):
                return summary
        return ""


class StoredRows:
    """The rows ``WholeSummaries`` read in batches, behind the three reads ``ReferenceSummaries`` makes, so one place decides what a summary is."""

    def __init__(self, relations: Mapping[str, list], messages: Mapping[str, dict], attachments: Mapping[str, list]) -> None:
        self.relations, self.messages, self.attachments = relations, messages, attachments

    def list_semantic_relations_by_object_state(self, key: str) -> list[dict[str, Any]]:
        return self.relations.get(key) or []

    def get_record(self, model: str, record_id: str) -> dict[str, Any] | None:
        return self.messages.get(record_id)

    def list_reference_attachments_by_lineage(self, lineage_id: str) -> list[dict[str, Any]]:
        return self.attachments.get(lineage_id) or []


class WholeSummaries(ReferenceSummaries):
    """The same summaries for the story leads file, a pack's References at a time: 25 to a request, several requests at once. A big pack holds hundreds of References
    or more, and one by one they can take longer than the router may run. Raises ``SignalsCutShort`` when the time is out, and any failed read."""

    def __init__(self, *arguments: Any, out_of_time: Callable[[], bool] = lambda: False) -> None:
        super().__init__(*arguments)
        self.out_of_time = out_of_time

    def read_many(self, lineage_ids: Iterable[str]) -> None:
        wanted = [lineage for lineage in dict.fromkeys(lineage_ids) if lineage not in self.found]
        if not wanted:
            return
        if self.out_of_time():
            raise SignalsCutShort("the time ran out while the summaries of the References were read")
        relations = index_rows(self.client, "semanticRelationsByObjectState", [f"reference#{lineage}#current" for lineage in wanted])
        message_ids = [str(row["subjectId"]) for rows in relations.values() for row in rows
                       if row.get("subjectKind") == "message" and row.get("subjectId") and SUMMARY_PREDICATE.match(str(row.get("relationTypeKey") or row.get("predicate") or ""))]
        messages = self.client.get_records_by_id("Message", message_ids) if message_ids else {}
        attachments = index_rows(self.client, "referenceAttachmentsByReferenceLineageAndSortKey", wanted)
        reader = ReferenceSummaries(StoredRows(relations, messages, attachments), self.attachment_summary, self.titles)
        self.found.update((lineage, reader.read(lineage)) for lineage in wanted)


def attachment_metadata(attachment: Mapping[str, Any]) -> dict[str, Any]:
    raw = attachment.get("metadata")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def concept_catalogue(client: Any) -> tuple[dict[str, ConceptInfo], dict[str, dict[str, Any]]]:
    """(concept facts by lineage id and by id, SemanticNode row by hashtag) for the accepted, current SemanticNodes. When two kinds share a name the
    first node key in order owns the hashtag."""
    concepts: dict[str, ConceptInfo] = {}
    by_hashtag: dict[str, dict[str, Any]] = {}
    nodes = [row for row in client.list_records("SemanticNode") if row.get("versionState", CURRENT) == CURRENT and row.get("status") == ACCEPTED_NODE]
    for node in sorted(nodes, key=lambda row: str(row.get("nodeKey") or "")):
        hashtag = concept_hashtag(str(node.get("nodeKey") or ""))
        if not hashtag or hashtag in by_hashtag:
            continue
        info = ConceptInfo(
            name=str(node.get("displayName") or hashtag.removeprefix("#")), kind=str(node.get("nodeKind") or "concept"),
            description=str(node.get("description") or ""), hashtag=hashtag,
        )
        by_hashtag[hashtag] = node
        for key in (node.get("lineageId"), node.get("id")):
            if key:
                concepts[str(key)] = info
    return concepts, by_hashtag


def load_pack_lookups(client: Any, context: Mapping[str, Any], *, attachment_summary: AttachmentSummary | None = None,
                      vector_provider: Any = None, titles: Mapping[str, str] | None = None, whole: bool = False,
                      out_of_time: Callable[[], bool] = lambda: False) -> tuple[PackLookups, dict[str, dict[str, Any]]]:
    """(the lookups the pack builders are given, the concept nodes by hashtag). ``context`` is ``ideas.context.load_context``'s result.
    ``vector_provider`` (``get_vector`` / ``query_by_vector``) is what the cluster signal reads; None skips that signal."""
    concepts, concept_nodes = concept_catalogue(client)
    summaries = WholeSummaries(client, attachment_summary, titles, out_of_time=out_of_time) if whole else ReferenceSummaries(client, attachment_summary, titles)
    lookups = PackLookups(
        concepts=concepts, summaries=summaries, mission=str(context.get("mission") or ""),
        policy=str(context.get("policy") or ""), allowed_sections=tuple(str(section["title"]) for section in context.get("sections") or ()),
        vector_provider=vector_provider, whole=whole,
    )
    return lookups, concept_nodes


@dataclass(frozen=True)
class SignalRun:
    """What one publication's run walks: the packs it offers (ranked, repeats held back), and whether single items are drafted."""

    inputs: SignalInputs
    packs: tuple[Pack, ...]
    packs_skipped_no_new_evidence: int
    single_items: bool
    concept_nodes: Mapping[str, Mapping[str, Any]]
    gate: Any = None
    summaries: Any = None   # the ``ReferenceSummaries`` the packs read; the single-item path reads the same chain
    held_back: tuple[Pack, ...] = ()   # the packs an idea already covers with nothing new: not offered for drafting, but detected (the packs file lists them)

    def queue(self, candidates: list[MonitoredItem]) -> list[QueueEntry]:
        """The packs and the scored single-item candidates in one ordered queue. A candidate with no evidence is not in it."""
        return ordered_queue(self.packs, score_items(self.inputs, candidates) if self.single_items else [])

    def pack_records(self) -> list[dict[str, Any]]:
        return [
            {"packId": pack.pack_id, "signal": pack.signal_type, "anchor": pack.anchor, "correctedPValue": pack.signal["correctedPValue"],
             "surprise": pack.surprise, "dateBasis": pack.signal.get("dateBasis"), "acceptedReferences": len(pack.accepted_lineage_ids),
             "attempted": False, "ideas": 0}
            for pack in self.packs
        ]


def prepare_signal_run(
    client: Any, *, site: str, context: Mapping[str, Any], now: datetime, signals: tuple[str, ...] | None, single_items: bool, gate: Any = None,
    attachment_summary: AttachmentSummary | None = None, vector_provider: Any = None, out_of_time: Callable[[], bool] = lambda: False,
    whole: bool = False, story_rows: list[dict[str, Any]] | None = None,
) -> SignalRun:
    """The one read pass and the packs of ``site``. ``signals`` is the closed set the publication asked for (None: every signal that has data).
    ``whole`` reads all of the publication, its vector index included, or raises (``load_signal_inputs``)."""
    inputs = load_signal_inputs(client, site=site, now=now, out_of_time=out_of_time, whole=whole, story_rows=story_rows)
    lookups, concept_nodes = load_pack_lookups(client, context, attachment_summary=attachment_summary, vector_provider=vector_provider,
                                               titles={row.lineage_id: row.title for row in inputs.accepted}, whole=whole, out_of_time=out_of_time)
    built = [pack for pack in build_packs(inputs, lookups, now=now) if signals is None or pack.signal_type in signals]
    suppression = suppress_repeats(rank_packs(built), inputs.ideas)
    return SignalRun(
        inputs=inputs, packs=suppression.kept, packs_skipped_no_new_evidence=suppression.packsSkippedNoNewEvidence, single_items=single_items,
        concept_nodes=concept_nodes, gate=gate, summaries=lookups.summaries, held_back=suppression.skipped,
    )
