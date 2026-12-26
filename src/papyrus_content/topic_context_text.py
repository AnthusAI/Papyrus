"""The cluster context an item carries to the Cyclotron, as text (PPY-2a8d9a slices B and C).

``topic_context`` stores, once per analysis run, each cluster's centre and extent, its accepted and pending counts and the published Stories linked to its members with their stars.
This module turns that stored document and the item's own summary vector into the short text the Cyclotron's classifier reads next to the item: where the item falls among what the
publication has already accepted and published. It states facts and makes no score; the Cyclotron's decision model weighs them.

At decision time the item is a discovery, not yet a Reference, so it has no stored vector: the caller embeds the item's summary once (the embedder that wrote the stored vectors) and
``describe`` places it with the same rule slice A uses (``topic_context.place``), against the stored centres: cost grows with the number of clusters, and nothing is read from any Reference.

The text is bounded by the Cyclotron's own request budget (``REQUEST_BYTES``, its ``DECISION_REQUEST_BYTES``) rather than by a hand-picked count: the context may use a sixteenth of it, so the
item's text and examples keep the rest. Published Stories are listed best-rated first and the list ends "and N more" when it is cut. The same stored document and the same vector give the same text,
so identical items still share the Cyclotron's cached decision.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

from . import topic_context, topic_runs
from .model_defaults import DEFAULT_EMBEDDING_MODEL

REQUEST_BYTES = 65536   # the Cyclotron's DECISION_REQUEST_BYTES (decision_flywheel/request_composition.py)
CONTEXT_BYTES = REQUEST_BYTES // 16
FIELD_PREFIX = "context_"


def field_name(publication_id: str) -> str:
    """The item field a publication's context travels in; the Cyclotron binding names the same field (``contextField``)."""
    return f"{FIELD_PREFIX}{publication_id}"


def _story(story: Mapping[str, Any]) -> str:
    stars = story.get("stars")
    return f"{story.get('title') or 'Untitled'} ({stars} stars)" if stars else f"{story.get('title') or 'Untitled'} (unrated)"


def describe(document: Mapping[str, Any], vector: Sequence[float], *, limit: int = CONTEXT_BYTES) -> str:
    """The context text for one item vector against a stored context document; ``""`` when the document has no clusters."""
    topics = document.get("topics") or []
    if not topics:
        return ""
    placed = topic_context.place(vector, topics)
    topic = next(row for row in topics if int(row["topicId"]) == placed["topicId"])
    counts = f"accepted References in it: {topic['accepted']}; pending in it: {topic['pending']}"
    if placed["inside"]:
        head = f"nearest cluster: {topic['label']}"
    else:
        head = f"outside every cluster of our accepted References (nearest: {topic['label']}, similarity {placed['similarity']})"
    stories = [_story(story) for story in topic.get("stories") or []]

    def compose(shown: int) -> str:
        more = len(stories) - shown
        listed = ", ".join(stories[:shown]) + (f", and {more} more" if more else "") if stories else "none"
        return f"{head}; published Stories in it: {listed}; {counts}"

    shown = len(stories)
    while shown > 0 and len(compose(shown).encode("utf-8")) > limit:
        shown -= 1
    return compose(shown)[:limit]


class ClusterContext:
    """Per-item context for each publication that reads it: ``contexts(summary_text, publication_ids)`` -> ``{field name: text}``.

    ``read_document(publication_id)`` returns that publication's latest stored context document or None (read once per instance); ``embed(text)`` embeds the item's summary once for every
    publication. A publication with no document, or an item with no text to embed, simply carries no context field."""

    def __init__(self, read_document: Callable[[str], Mapping[str, Any] | None], embed: Callable[[str], Sequence[float]]) -> None:
        self.read_document, self.embed = read_document, embed
        self._documents: dict[str, Mapping[str, Any] | None] = {}

    def document(self, publication_id: str) -> Mapping[str, Any] | None:
        if publication_id not in self._documents:
            self._documents[publication_id] = self.read_document(publication_id)
        return self._documents[publication_id]

    def contexts(self, summary_text: str, publication_ids: Sequence[str]) -> dict[str, str]:
        if not summary_text.strip():
            return {}
        documents = {publication: self.document(publication) for publication in publication_ids}
        documents = {publication: document for publication, document in documents.items() if document and document.get("topics")}
        if not documents:
            return {}
        vector = self.embed(summary_text)
        texts = {publication: describe(document, vector) for publication, document in documents.items()}
        return {field_name(publication): text for publication, text in texts.items() if text}


def bucket_reader(s3: Any, buckets: Mapping[str, str]) -> Callable[[str], Mapping[str, Any] | None]:
    """A ``read_document`` over each publication's storage bucket (``topics/context/latest/publication.json``, then the run's context document)."""
    def read(publication_id: str) -> Mapping[str, Any] | None:
        bucket = buckets.get(publication_id)
        return topic_context.read_context(topic_runs.Store(s3, bucket)) if bucket else None

    return read


def openai_embedder(api_key: str, model: str = DEFAULT_EMBEDDING_MODEL) -> Callable[[str], Sequence[float]]:
    """Embed one text with the model that wrote the stored summary vectors (``monitoring_vectors.EMBEDDING_USD_PER_MILLION_TOKENS`` names the same one). The key is held in memory only."""
    import json
    import urllib.request

    def embed(text: str) -> Sequence[float]:
        request = urllib.request.Request("https://api.openai.com/v1/embeddings", data=json.dumps({"model": model, "input": text}).encode("utf-8"),
                                         headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=30) as response:  # nosec B310 - fixed OpenAI endpoint
            return json.loads(response.read().decode("utf-8"))["data"][0]["embedding"]

    return embed


def lambda_cluster_context(config: Mapping[str, Any], *, s3: Any = None, key: str | None = None) -> ClusterContext | None:
    """The router's provider for the publications its config lists in ``cyclotron.contextPublications``; None when it lists none.

    Raises ``ValueError`` when it lists some and cannot read them: a site's key or storage bucket missing is a configuration fault, never a quiet "no context"."""
    wanted = list((config.get("cyclotron") or {}).get("contextPublications") or [])
    if not wanted:
        return None
    buckets = {p["publicationId"]: p.get("siteBucket") for p in config["publications"] if p["publicationId"] in wanted}
    missing = [name for name in wanted if not buckets.get(name)]
    if missing:
        raise ValueError(f"cyclotron.contextPublications names {missing} with no siteBucket to read their cluster context from")
    if key is None:
        from .monitoring_stories import lambda_openai_key

        key = lambda_openai_key()
    if not key:
        raise ValueError("cluster context needs the OpenAI key (ENRICHMENT_OPENAI_KEY_PARAMETER) to embed each item's summary")
    if s3 is None:
        import boto3

        s3 = boto3.client("s3")
    return ClusterContext(bucket_reader(s3, buckets), openai_embedder(key))
