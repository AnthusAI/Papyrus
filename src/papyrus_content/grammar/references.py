"""The ``papyrus references`` commands."""
from ._text import tolerant
from ..command_registry import Former, Group, Positional, Verb, ID, QUERY, REV_FLAGS, PAGE_HELP, STALE

GROUP = Group("references", "Daily & Discovery", "Sources the newsroom has collected, to accept or reject.", ("Discover", "Curate", "Links"), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("references:search", "references", "search", "Discover", "Find References by a phrase in the title or address.",
         f"Find current References whose title or source address contains the phrase, in any case. Each hit shows its id, version-id and revision, star rating, curation status and the Cyclotron's predicted accept probability. A search that runs out of time returns partial results with a next-token. {PAGE_HELP}",
         ('papyrus references search "climate bill" --limit 10',), positionals=(QUERY,)),
    Verb("references:show", "references", "show", "Discover", "Read one Reference with its version-id and revision.",
         "Read a current Reference: its title, source address, star rating, curation status and the Cyclotron's prediction. The version-id and revision it prints are what approve, reject, set-rating, clear-rating and set-section must quote.",
         ("papyrus references show ref-123",), positionals=(ID,)),
    # --- references curation (PPY-617c64) ---
    Verb("references:read-text", "references", "read-text", "Discover", "Read a slice of a Reference's captured text.",
         "Read the text the newsroom captured for a Reference, a slice at a time. --offset is where to start (default 0) and --length how many characters to return (1 to 50000, default 20000). "
         "The answer says the total length, whether the capture was cut short, and the offset to pass next. A Reference with no captured text says so.",
         ("papyrus references read-text ref-123", "papyrus references read-text ref-123 --offset 20000 --length 20000"), positionals=(ID,)),
    Verb("references:add", "references", "add", "Curate", "Add a source by its address; it is approved at once.",
         "Add a web address as a Reference. A source added by hand is approved at once and never waits in the pending queue; --rating also rates it (1 to 5). "
         "--title and --rationale are required: say what the source is and why it belongs. An address that is already a Reference is not added twice; if it was waiting for approval it is approved. "
         "An address a person already rejected stays rejected and the answer says so; use references approve to reverse that. The answer says the source is manual.",
         ('papyrus references add https://example.org/report --title "City budget report" --rationale "Primary source for the budget story" --rating 4',),
         positionals=(Positional("url", "url"),)),
    Verb("references:decide", "references", "approve", "Curate", "Accept a Reference into the newsroom's sources.",
         f"Accept the Reference. {STALE} --note records why.",
         ('papyrus references approve ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Primary source"',), positionals=(ID,), flags=REV_FLAGS, fixed={"decision": "accept"}),
    Verb("references:decide", "references", "reject", "Curate", "Reject a Reference, with a reason.",
         f"Reject the Reference. {STALE} --note is the reason and is required; --reason-code files it under one of the standard reasons (its allowed values are in the usage line).",
         ('papyrus references reject ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Off topic" --reason-code out_of_scope',), positionals=(ID,), flags=REV_FLAGS,
         fixed={"decision": "reject"}, required=("note",)),
    Verb("references:set-stars", "references", "set-rating", "Curate", "Rate a Reference from 1 to 5 stars.",
         f"Set a Reference's star rating. {STALE}",
         ("papyrus references set-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --stars 4",), positionals=(ID,), flags=REV_FLAGS),
    Verb("references:clear-stars", "references", "clear-rating", "Curate", "Remove a Reference's star rating.",
         f"Clear a Reference's star rating, leaving it unrated. Its approval is not changed. {STALE}",
         ("papyrus references clear-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z",), positionals=(ID,), flags=REV_FLAGS),
    Verb("references:set-section", "references", "set-section", "Curate", "Set or clear an accepted Reference's section.",
         f"Put an accepted Reference in a section, named by its title, its slug or its id, or remove it from its section with --clear. Give one of --section and --clear. The approval, note and star rating are not changed. {STALE}",
         ("papyrus references set-section ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --section security", "papyrus references set-section ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --clear"),
         positionals=(ID,), flags=REV_FLAGS),
    Verb("references:link-concept", "references", "link-concept", "Links", "Tag a Reference with an accepted Concept.",
         "Tag the Reference with a Concept that already exists, named exactly by its node key, #hashtag, name or alias. A Concept is never created here. The answer says whether the tag was written or was already there, "
         "and whether the Concept has a public page. A tag a person rejected stays rejected. --note says why.",
         ('papyrus references link-concept ref-123 --concept "city council"',), positionals=(ID,)),
    Verb("references:unlink-concept", "references", "unlink-concept", "Links", "Remove a Concept tag from a Reference.",
         "Remove the Concept tag an editor or agent added to the Reference. The tag is rejected, not deleted, so it records who removed it and why (--note) and can be reinstated in the newsroom. "
         "A tag found by text extraction cannot be removed here; reject it in the newsroom. The answer says removed, or absent when there was no tag.",
         ('papyrus references unlink-concept ref-123 --concept "city council" --note "Not about the council"',), positionals=(ID,)),
)

# The second words the old dispatch still serves for this group until their own slices move them. ``search`` and ``list`` belong to the search slice, which
# removes them from here when it moves them.
LEGACY_ROUTES = (
    "list", "search", "register", "link", "check-links", "request-delegation", "capture-transcripts", "repair-titles", "capture-thumbnails",
    "curate-recent", "summaries", "summarize", "summarize-batch", "summary-cleanup-legacy", "quality", "title-subtitle",
    "accept-linked", "audit", "auto-accept", "auto-section", "backfill-corpus-storage-paths", "backfill-feed-keys", "backfill-medium", "backfill-monitor-deliveries",
    "backfill-public-fields", "backfill-publication-dates", "backfill-reviewed-feed-key", "backfill-vote-details", "backfill-word-index",
    "create-doi-backfill-assignment", "create-from-catalog", "create-from-catalog-split", "create-identifier-backfill-assignment", "curate", "decide-relevance",
    "decide-site-sections", "doi-backfill-now", "duplicates", "enrich-images", "execute-doi-backfill", "execute-identifier-backfill", "export-analysis-manifest",
    "export-relevance-recording", "export-scope-training", "find-discover-citation-led", "find-fetch-pdf-queue", "find-fetch-url-text", "find-resolve-citation-stubs",
    "freeze-priming-cross-validation", "freeze-priming-held-out", "identifier-backfill-now", "label", "labels", "list-predictions", "make-catalog", "prepare-catalog",
    "process-accession-now", "process-attach-extracted-text", "process-create-accession-assignments", "process-dedupe-identifiers", "process-extract-text-now",
    "process-fetch-pdf-queue", "process-fetch-url-text", "process-filter-text", "process-generate-metadata", "process-recount-citation-counts", "process-status",
    "promote", "prove-priming", "prove-priming-cross-validated", "prove-site-sections", "queue-enrichment", "queue-predictions", "retire-citation-stubs",
    "retire-junk-suggestions", "review-classification", "review-curation", "suggest-links", "unlabel",
)

FORMER = (
    Former("references text", ("references read-text",)),
    Former("references decide", ("references approve", "references reject")),
    Former("references set-stars", ("references set-rating",)),
    Former("references concept-search", ("knowledge concepts search",)),
    Former("references concept-get", ("knowledge concepts show",)),
)


@tolerant
def _show(result: dict, arguments: dict) -> list[str]:
    """``key: value`` lines for the Reference, then the console address (or why there is none)."""
    card = result["reference"]
    lines = [f"{key}: {card[key]}" for key in sorted(card) if card[key] not in (None, "")]
    try:
        from ..console_links import reference_url, resolve_console_url

        lines.append(f"console: {reference_url(resolve_console_url(), card.get('lineageId') or card['id'])}")
    except Exception as error:   # noqa: BLE001 - no console address is a fact to show, not a failure
        lines.append(f"console: unavailable ({' '.join(str(error).split())[:120]})")
    return lines


@tolerant
def _read_text(result: dict, arguments: dict) -> list[str]:
    """The captured text, preceded by what a reviewer needs to trust it (the lines `papyrus references text` printed)."""
    found = result["text"]
    if found is None:
        return [f"reference: {result.get('referenceId')}", f"url: {result.get('url')}",
                f"capture: {result.get('captureStatus')}" + (f" ({result['captureReason']})" if result.get("captureReason") else ""), f"note: {result.get('note')}"]
    lines = [f"reference: {found['referenceId']}", f"url: {found['url']}", f"source: {found['source']}" + (f" ({found['sourceKind']})" if found.get("sourceKind") else ""),
             f"captured-at: {found.get('capturedAt') or 'unknown'}", f"total-characters: {found['totalCharacters']}",
             f"offset: {found['offset']}  returned: {found['returnedCharacters']}",
             f"truncated: {'yes (the page was larger than the reader takes and was cut)' if found['truncated'] else 'no'}"]
    lines += [f"note: {flag}" for flag in found.get("flags") or []]
    lines.append(f"next: {'--offset ' + str(found['nextOffset']) if found.get('nextOffset') is not None else 'end of text'}")
    return [*lines, "---", found["text"]]


TEXT_RENDERERS = {"references show": _show, "references read-text": _read_text}
