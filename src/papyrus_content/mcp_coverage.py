"""``papyrus stories coverage`` (PPY-1ef7bb): what the newsroom has already published or is drafting about a lead, read before a pitch is committed.

Mixed into ``command_runner.StaffReads`` so the hosted tools and the command line run the same handler. It reads the search document (Stories and References), the
Story-Reference link index and the stored topic cluster context; it scans no table and makes no model call. ``story_coverage`` holds the pure parts.
"""
from __future__ import annotations

from typing import Any

from . import story_coverage as coverage

DEFAULT_LIMIT = 8


def _message(error: Exception) -> str:
    return f"{type(error).__name__}: {error}" if not str(error) else str(error)


class StaffCoverage:
    #: A stand-in for ``lead_embedding.embed_lead`` (tests); None embeds a free-text lead with the site's OpenAI key.
    lead_embedder = None

    def story_coverage(self, principal, *, lineageId=None, reference=None, url=None, text=None, limit=DEFAULT_LIMIT) -> dict:
        from papyrus_knowledge_query.reference_search import query_terms

        from .command_runner import InvalidArgument, NotFound, Unavailable

        self._require_staff(principal)
        given = {name: value for name, value in (("story", lineageId), ("reference", reference), ("url", url), ("text", text)) if isinstance(value, str) and value.strip()}
        if len(given) != 1:
            raise InvalidArgument("Give exactly one lead: a Story (--story), a Reference (--reference), an address already in the corpus (--url) or the lead's text.")
        kind, value = next(iter(given.items()))
        limit = DEFAULT_LIMIT if limit is None else limit

        story_entries, story_error = self._coverage_entries(principal, "stories")
        reference_entries, reference_error = self._coverage_entries(principal, "references") if kind in ("url", "text") else (None, None)

        # --- the lead: its text for the words, its own Story and its References for the links and the vectors ---
        story_lineage: str | None = None
        reference_lineages: list[str] | None = []   # None: the Story's links could not be read
        reference_lineages_error = None
        if kind == "url":
            if reference_entries is None:
                raise Unavailable(f"The address cannot be looked up because the References are not readable: {reference_error}")
            found = coverage.reference_for_url(reference_entries, value)
            if found is None:
                raise NotFound(f"No Reference in the corpus has the address {' '.join(value.split())[:200]!r}. Give the page's text as the lead instead.")
            reference = str(found["lineageId"])
        if kind == "text":
            lead = {"kind": "text", "title": None, "text": value}
        else:
            from .association_suggestions import item_text

            try:
                item = item_text(self.client, "item" if kind == "story" else "reference", value if kind != "url" else reference)
            except ValueError as error:
                raise NotFound(str(error)) from None
            lead = {"kind": kind, "title": item["title"], "lineageId": item["lineageId"], "text": " ".join(part for part in (item["title"], item["summary"], item["body"]) if part)}
            if kind == "story":
                story_lineage = item["lineageId"]
                try:
                    from .story_reporting import story_references

                    reference_lineages = [str(row["referenceLineageId"]) for row in story_references(self.client, story_lineage) if row.get("referenceLineageId")]
                except Exception as error:   # noqa: BLE001 - the shared-References and topic sources then say they were not checked
                    reference_lineages, reference_lineages_error = None, _message(error)
            else:
                reference_lineages = [item["lineageId"]]
        terms = query_terms(lead["text"])
        if not terms:
            raise InvalidArgument("The lead has no words to look for.")
        exclude = {story_lineage} if story_lineage else set()
        sources: dict[str, dict[str, Any]] = {}
        evidence: dict[str, list[dict[str, Any]]] = {}

        # --- keyword ---
        if story_entries is None:
            sources[coverage.KEYWORD] = coverage.not_checked(story_error)
        else:
            from .mcp_discovery import primary_language_of

            found = coverage.keyword_evidence(story_entries, terms, primary_language_of(self.client), exclude)
            for lineage, item in found.items():
                evidence.setdefault(lineage, []).append(item)
            sources[coverage.KEYWORD] = coverage.checked(len(found), words=len(terms))

        # --- shared References ---
        titles: dict[str, str] = {}
        how = "cites a Reference the lead Story also cites" if kind == "story" else "cites the lead Reference"
        links_for = reference_lineages
        links_error = reference_lineages_error
        if kind == "text":
            if reference_entries is None:
                links_for, links_error = None, reference_error
            else:
                matching = coverage.matching_references(reference_entries, terms, limit)
                links_for = [str(entry["lineageId"]) for entry in matching]
                titles = {str(entry["lineageId"]): str(entry.get("title") or "") for entry in matching}
                how = "cites a Reference that matches the lead's words"
        if links_for is None:
            sources[coverage.REFERENCES] = coverage.not_checked(links_error)
        else:
            try:
                from .topic_stories import reference_links

                shared = coverage.reference_evidence(reference_links(self.client, links_for), titles, how, exclude) if links_for else {}
                for lineage, items in shared.items():
                    evidence.setdefault(lineage, []).extend(items)
                sources[coverage.REFERENCES] = coverage.checked(len(shared), references=len(links_for), **({} if links_for else {"note": "The lead has no Reference to share."}))
            except Exception as error:   # noqa: BLE001
                sources[coverage.REFERENCES] = coverage.not_checked(_message(error))

        # --- topic clusters ---
        if kind != "text" and reference_lineages is None:
            sources[coverage.TOPICS] = coverage.not_checked(reference_lineages_error)
        else:
            sources[coverage.TOPICS], clustered = self._coverage_topics(principal, reference_lineages or [], exclude, text=value if kind == "text" else None)
            for lineage, items in clustered.items():
                evidence.setdefault(lineage, []).extend(items)

        hits = self._coverage_hits(evidence, story_entries, limit)
        missing = [name for name in coverage.SOURCES if not sources[name]["checked"]]
        return {"lead": {key: lead[key] for key in ("kind", "title", "lineageId") if lead.get(key)} | {"words": len(terms)}, "summary": coverage.summary_line(hits["total"], sources),
                "total": hits["total"], "hits": hits["rows"], "sources": sources, "notChecked": missing, **({"consoleNote": hits["consoleNote"]} if hits["consoleNote"] else {})}

    def _coverage_entries(self, principal, kind: str):
        """``(entries, None)`` from the search document, or ``(None, why it could not be read)``; a caller that is not staff is refused, not reported."""
        from .command_runner import ToolForbidden

        try:
            return self._search_store(principal, kind).entries(kind), None
        except ToolForbidden:
            raise
        except Exception as error:   # noqa: BLE001 - a source that fails is reported NOT CHECKED, never as no coverage
            return None, _message(error)

    def _coverage_topics(self, principal, reference_lineages: list[str], exclude: set[str], *, text: str | None = None):
        """``(source status, {story lineage: [evidence]})`` from the stored cluster context: the lead's vectors placed into its clusters.

        A Reference or a Story is placed by the stored summary vectors of the Reference(s) it is or cites. Free text is embedded here (``lead_embedding``: the model the summary
        vectors use, the site's OpenAI key, the cost recorded and returned); a lead that cannot be embedded makes the source NOT CHECKED with the reason, never a guess."""
        from . import lead_embedding, topic_context
        from .mcp_topics import default_vector_data_reader

        try:
            context = topic_context.read_context(self._topic_store(principal), None)
            if context is None:
                return coverage.not_checked(coverage.NO_CONTEXT), {}
            extra: dict[str, Any] = {}
            if text is not None:
                embedded = (self.lead_embedder or lead_embedding.embed_lead)(text)
                vectors = {coverage.LEAD_TEXT: embedded.vector}
                extra["embedding"] = {"model": embedded.model, "tokens": embedded.tokens, "costUsd": embedded.cost_usd}
                without: list[str] = []
            else:
                if not reference_lineages:
                    return coverage.not_checked("The lead cites no Reference, so it has no summary vector to place."), {}
                vectors = topic_context.stored_vectors(self.vector_data_reader or default_vector_data_reader(), reference_lineages)
                if not vectors:
                    return coverage.not_checked("None of the lead's References has a stored summary vector yet, so nothing could be placed into a cluster."), {}
                without = [lineage for lineage in reference_lineages if lineage not in vectors]
            found, placements = coverage.topic_evidence(context, vectors, exclude)
            return coverage.checked(len(found), run=context["runId"], placedAt=context.get("createdAt"), analysisCreatedAt=context.get("analysisCreatedAt"), placements=placements,
                                    withoutVector=without, **extra), found
        except Exception as error:   # noqa: BLE001 - NOT CHECKED with the reason (an embedding that failed included), never a quiet fallback
            return coverage.not_checked(_message(error)), {}

    def _coverage_hits(self, evidence: dict[str, list[dict[str, Any]]], story_entries, limit: int) -> dict[str, Any]:
        """The ranked Stories with their details. A Story named only by a link or a cluster takes its details from the search document, else from its newest version."""
        by_lineage = {str(entry["lineageId"]): entry for entry in story_entries or ()}
        unknown = [lineage for lineage in evidence if lineage not in by_lineage]
        states: dict[str, dict] = {}
        if unknown:
            try:
                from .topic_stories import story_states

                states = story_states(self.client, unknown)
            except Exception:   # noqa: BLE001 - the hit keeps its id and its evidence; the details are what could not be read
                states = {}
        rows = []
        for lineage, items in evidence.items():
            entry, state = by_lineage.get(lineage), states.get(lineage)
            if (entry or state or {}).get("stage") in coverage.ARCHIVED:
                continue
            rows.append(coverage.hit_row(lineage, entry, state, items))
        rows.sort(key=coverage.ranking_key)
        base, note = None, None
        try:
            from .console_links import resolve_console_url

            base = resolve_console_url()
        except Exception as error:   # noqa: BLE001 - a link is a convenience; `show` is on every row
            note = _message(error)
        if base:
            from .console_links import story_newsroom_path, story_url

            for row in rows[:limit]:
                row["console"] = story_url(base, story_newsroom_path({"lineageId": row["lineageId"]}))
        return {"total": len(rows), "rows": rows[:limit], "consoleNote": note}
