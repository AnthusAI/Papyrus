"""The ``papyrus references`` commands."""
from ._text import tolerant
from ..command_registry import CLI_ANY, OPERATOR_WRITE, Former, Group, Positional, Verb, ID, QUERY, REV_FLAGS, PAGE_HELP, STALE
from ._wrapped import TAKES_ITS_FLAGS, wrapped

GROUP = Group("references", "Daily & Discovery", "Sources the newsroom has collected, to accept or reject.", ("Discover", "Curate", "Links", "Intake", "Text & metadata", "Classify & prove", "Maintain"), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("references:show", "references", "show", "Discover", "Read one Reference with its version-id and revision.",
         "Read a current Reference: its title, source address, star rating, curation status, section, the Cyclotron's prediction and the progress of its intake (capture and prediction). The version-id and revision it prints are what approve, reject, set-rating, clear-rating and set-section must quote.",
         ("papyrus references show ref-123",), positionals=(ID,), card=True),
    # --- references curation (PPY-617c64) ---
    Verb("references:read-text", "references", "read-text", "Discover", "Read a slice of a Reference's captured text.",
         "Read the text the newsroom captured for a Reference, a slice at a time. --offset is where to start (default 0) and --length how many characters to return (1 to 50000, default 20000). "
         "The answer says the total length, whether the capture was cut short, and the offset to pass next. A Reference with no captured text says so.",
         ("papyrus references read-text ref-123", "papyrus references read-text ref-123 --offset 20000 --length 20000"), positionals=(ID,)),
    Verb("references:add", "references", "add", "Curate", "Add a source by its address; it is approved at once.",
         "Add a web address as a Reference. A source added by hand is approved at once and never waits in the pending queue; --stars also rates it (1 to 5) and --section files it in a section (a title, slug or id). "
         "--title and --rationale are required: say what the source is and why it belongs. An address that is already a Reference is not added twice; if it was waiting for approval it is approved. "
         "An address a person already rejected stays rejected and the answer says so; use references approve to reverse that. The answer says the source is manual. It returns as soon as the Reference is recorded and approved; its text capture, preview and prediction continue on the site, and references show prints their progress.",
         ('papyrus references add https://example.org/report --title "City budget report" --rationale "Primary source for the budget story" --stars 4 --section security',),
         positionals=(Positional("url", "url"),)),
    Verb("references:approve", "references", "approve", "Curate", "Accept a Reference into the newsroom's sources.",
         f"Accept the Reference. {STALE} --note records why.",
         ('papyrus references approve ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Primary source"',), positionals=(ID,), flags=REV_FLAGS, fixed={"decision": "accept"}, card=True),
    Verb("references:reject", "references", "reject", "Curate", "Reject a Reference, with a reason.",
         f"Reject the Reference. {STALE} --note is the reason and is required; --reason-code files it under one of the standard reasons (its allowed values are in the usage line). "
         "A person's rejection wins over an agent's star: a star from an agent on the hosted tools is saved but leaves the Reference rejected, while a person's own star accepts it again (rating a Reference approves it).",
         ('papyrus references reject ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Off topic" --reason-code out_of_scope',), positionals=(ID,), flags=REV_FLAGS,
         fixed={"decision": "reject"}, required=("note",), card=True),
    Verb("references:set-rating", "references", "set-rating", "Curate", "Rate a Reference from 1 to 5 stars.",
         f"Set a Reference's star rating. Rating a Reference approves it: a star on a pending, rejected or archived Reference accepts it as the person who rated, a star on an acceptance the router or an agent made confirms it as that person's and keeps its section, and a person's own acceptance is left as it was. "
         f"A star from an agent on the hosted tools accepts a pending or archived Reference or one a machine rejected, leaves any acceptance as it was, and never overrides a rejection a person made: the rating is saved and the Reference stays rejected. {STALE}",
         ("papyrus references set-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --stars 4",), positionals=(ID,), flags=REV_FLAGS, card=True),
    Verb("references:clear-rating", "references", "clear-rating", "Curate", "Remove a Reference's star rating.",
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
    # --- references operator commands (legacy-routes slice): the editorial link between two References ---
    Verb("references:link-reference", "references", "link-reference", "Links", "Link a Reference to another Reference.",
         "Link the Reference to another Reference (--to) with --predicate: how they relate, one of the values in the usage line (the default is the first). --note says why. "
         "Linking the same pair with the same predicate again changes nothing. To tag a Reference with a Concept use link-concept; a Concept tag is refused here.",
         ('papyrus references link-reference ref-123 --to ref-456 --predicate supports --note "Same budget figures"',), positionals=(ID,), flags={"toReference": "to"}),
    # --- end references operator commands ---
)

# --- references operator commands (legacy-routes slice) -------------------------------------------------------------------------------------------
# Command-line commands that pass the words after them, unparsed, to the function they always ran. A command an editor runs signed in is marked cli=True; the rest need
# AWS credentials (papyrus --auth iam). Each is listed as (verb, stage, function, summary), and the function is relative to papyrus_content unless it names its package.
_GROUP_COMMANDS = "papyrus.operator.group_commands:"
_COMMANDS = "references_commands:"


def _rows(rows: tuple[tuple, ...]) -> tuple[Verb, ...]:
    return tuple(wrapped("references", verb, function, stage, summary, TAKES_ITS_FLAGS, "--help", lane=CLI_ANY if signed_in else OPERATOR_WRITE, writes=writes)
                 for verb, stage, function, summary, signed_in, writes in rows)


VERBS += _rows((
    ("create-concept", "Links", "signed_in_concepts:references_create_concept", "Make a Concept and tag a Reference with it.", True, True),
    ("add-to-local-pod", "Intake", _GROUP_COMMANDS + "references_add_to_local_pod", "Register a Reference in the local pod; no site is touched.", True, True),
    ("make-catalog", "Intake", "cli:references_make_catalog", "Turn a text file of URLs into a catalog file.", True, False),
    ("prepare-catalog", "Intake", "cli:references_prepare_catalog", "Add steering-config defaults to a catalog.", False, False),
    ("create-from-catalog", "Intake", "cli:references_register_catalog", "File a catalog's sources as pending References.", True, True),
    ("create-from-catalog-split", "Intake", "cli:references_register_catalog_split", "Split a catalog into research and news corpora and file each.", False, True),
    ("capture-transcripts", "Intake", "references_transcripts:command", "Capture the transcripts of video References.", True, True),
    ("capture-thumbnails", "Intake", "references_thumbnails:command", "Capture thumbnails for References that have none.", True, True),
    ("discover-cited-sources", "Intake", _COMMANDS + "references_discover_citation_led", "Find the sources that accepted References cite.", False, True),
    ("fetch-source-documents", "Intake", _COMMANDS + "references_find_url_text", "Fetch the documents behind References, ready to extract text.", False, True),
    ("fetch-queued-pdf-sources", "Intake", _COMMANDS + "references_find_pdf_url_text_queue", "Fetch the queued PDF sources, ready to extract text.", False, True),
    ("resolve-citation-stubs", "Intake", _COMMANDS + "references_process_resolve_citation_stubs", "Turn citation stubs into full References.", False, True),
    ("retire-citation-stubs", "Intake", _COMMANDS + "references_retire_citation_stubs", "Retire the citation stubs that were resolved or are junk.", False, True),
    ("extract-text", "Text & metadata", _COMMANDS + "references_fetch_url_text", "Extract the text of References from their fetched documents.", False, True),
    ("extract-queued-pdf-text", "Text & metadata", _COMMANDS + "references_fetch_pdf_url_text_queue", "Extract the text of the queued PDF sources.", False, True),
    ("extract-text-now", "Text & metadata", _COMMANDS + "references_extract_text_now", "Extract the text of one Reference now.", False, True),
    ("attach-extracted-text", "Text & metadata", _COMMANDS + "references_attach_extracted_text", "Attach extracted text to its References.", False, True),
    ("filter-extracted-text", "Text & metadata", _COMMANDS + "references_filter_extracted_text", "Filter boilerplate out of extracted text.", False, True),
    ("generate-metadata-from-text", "Text & metadata", _COMMANDS + "references_generate_metadata_from_text", "Fill in a Reference's metadata from its extracted text.", False, True),
    ("recount-citations", "Text & metadata", _COMMANDS + "references_recount_citation_counts", "Recount how often each Reference is cited.", False, True),
    ("merge-duplicate-identifiers", "Text & metadata", _COMMANDS + "references_process_dedupe_identifiers", "Merge Reference identifiers that name the same work.", False, True),
    ("show-process-status", "Text & metadata", _COMMANDS + "references_show_process_status", "Show how far the source-processing pipeline has got.", False, False),
    ("create-accession-assignments", "Text & metadata", _COMMANDS + "references_create_accession_assignments_command", "Create the assignments that accession sources.", False, True),
    ("run-accession-now", "Text & metadata", _COMMANDS + "references_run_accession_now", "Accession sources now, without waiting for an assignment.", False, True),
    ("backfill-doi-now", "Text & metadata", _COMMANDS + "references_doi_backfill_now", "Look up missing DOIs now.", False, True),
    ("backfill-identifiers-now", "Text & metadata", _COMMANDS + "references_identifier_backfill_now", "Look up missing identifiers now.", False, True),
    ("create-doi-backfill-assignment", "Text & metadata", _COMMANDS + "references_create_doi_backfill_assignment", "Create the assignment that looks up missing DOIs.", False, True),
    ("execute-doi-backfill", "Text & metadata", _COMMANDS + "references_execute_doi_backfill", "Run a DOI backfill assignment.", False, True),
    ("create-identifier-backfill-assignment", "Text & metadata", _COMMANDS + "references_create_identifier_backfill_assignment", "Create the assignment that looks up identifiers.", False, True),
    ("execute-identifier-backfill", "Text & metadata", _COMMANDS + "references_execute_identifier_backfill", "Run an identifier backfill assignment.", False, True),
    ("repair-titles", "Text & metadata", "references_titles:command", "Repair References whose title is a placeholder.", True, True),
    ("resolve-subtitles", "Text & metadata", _GROUP_COMMANDS + "references_resolve_subtitles", "Split each Reference's title from its subtitle.", False, True),
    ("show-summary", "Text & metadata", _GROUP_COMMANDS + "references_show_summary", "Show the stored summaries of References.", False, False),
    ("refresh-summary", "Text & metadata", _GROUP_COMMANDS + "references_refresh_summary", "Write a new summary for one Reference.", False, True),
    ("summarize-corpus", "Text & metadata", _GROUP_COMMANDS + "references_summarize_corpus", "Write summaries for every Reference that has none.", False, True),
    ("delete-legacy-summaries", "Text & metadata", _GROUP_COMMANDS + "references_delete_legacy_summaries", "Delete summaries written in the old format.", False, True),
    ("enrich-images", "Text & metadata", "reference_images:references_enrich_images", "Find an image for each Reference that has none.", False, True),
    ("queue-enrichment", "Text & metadata", _COMMANDS + "references_queue_enrichment", "Queue image enrichment for References that need it.", False, True),
    ("accept-linked", "Curate", _COMMANDS + "references_accept_linked", "Accept every pending Reference already linked to a Story or Concept.", True, True),
    ("promote-to-article", "Curate", _COMMANDS + "references_promote", "Save a draft article from a monitor record's Reference.", False, True),
    ("suggest-links", "Links", _COMMANDS + "references_suggest_links", "Suggest related References and Concepts from the vector index.", False, True),
    ("accept-automatically", "Classify & prove", _COMMANDS + "references_auto_accept", "Run the router's automatic acceptance against one site.", False, True),
    ("assign-sections-automatically", "Classify & prove", "site_auto_section:references_auto_section", "Give accepted References the section the site is sure of.", True, True),
    ("curate", "Classify & prove", "reference_curation:references_curate", "Curate a corpus's References with the site's rules.", False, True),
    ("curate-recent", "Classify & prove", _GROUP_COMMANDS + "references_curate_recent", "Curate the References that arrived recently.", False, True),
    ("curate-quality", "Classify & prove", _GROUP_COMMANDS + "references_curate_quality", "Check the quality of curation decisions.", False, False),
    ("review-curation", "Classify & prove", _COMMANDS + "references_review_curation", "Review how curation decided a set of References.", False, True),
    ("review-classification", "Classify & prove", _COMMANDS + "references_review_classification", "Review how References were classified.", False, True),
    ("decide-relevance", "Classify & prove", "relevance_sweep:references_decide_relevance", "Decide each pending Reference's relevance.", False, True),
    ("decide-site-sections", "Classify & prove", "site_sweep:references_decide_site_sections", "Decide each accepted Reference's section.", False, True),
    ("queue-predictions", "Classify & prove", _COMMANDS + "references_queue_predictions", "Queue a Cyclotron prediction for each pending Reference.", False, True),
    ("list-predictions", "Classify & prove", _COMMANDS + "references_list_predictions", "List the Cyclotron's predictions for a corpus.", False, False),
    ("audit-relevance", "Classify & prove", "relevance_audit:references_audit", "Audit the relevance decisions against people's decisions.", True, False),
    ("retire-junk-suggestions", "Classify & prove", _COMMANDS + "references_retire_junk_suggestions", "Retire suggested links that are junk.", False, True),
    ("export-analysis-manifest", "Classify & prove", _COMMANDS + "references_export_analysis_manifest", "Export the manifest an analysis run reads.", False, False),
    ("export-scope-training", "Classify & prove", _COMMANDS + "references_export_scope_training", "Export the training set for the scope classifier.", False, False),
    ("export-relevance-recording", "Classify & prove", "relevance_recording:references_export_relevance_recording", "Export a recording of relevance decisions.", False, False),
    ("freeze-priming-held-out", "Classify & prove", "priming_proof:references_freeze_priming_held_out", "Freeze the held-out set for a priming proof.", False, True),
    ("freeze-priming-cross-validation", "Classify & prove", "priming_proof:references_freeze_priming_cross_validation", "Freeze the folds for a cross-validated priming proof.", False, True),
    ("prove-priming", "Classify & prove", "priming_proof:references_prove_priming", "Prove priming helps on the held-out set.", False, True),
    ("prove-priming-cross-validated", "Classify & prove", "priming_proof:references_prove_priming_cross_validated", "Prove priming helps across the frozen folds.", False, True),
    ("prove-site-sections", "Classify & prove", "section_proof:references_prove_site_sections", "Prove the section classifier against people's decisions.", False, True),
    ("list-duplicates", "Maintain", _COMMANDS + "references_duplicates", "List References that duplicate each other.", False, False),
    ("list-link-problems", "Maintain", "concept_tags_commands:references_check_links", "List Concept tags that are not the official shape.", True, False),
    ("add-label", "Maintain", _COMMANDS + "references_label", "Give a Reference an authoritative label.", False, True),
    ("remove-label", "Maintain", _COMMANDS + "references_unlabel", "Remove an authoritative label from a Reference.", False, True),
    ("list-labels", "Maintain", _COMMANDS + "references_labels", "List the authoritative labels of References.", False, False),
    ("backfill-corpus-storage-paths", "Maintain", _COMMANDS + "references_backfill_corpus_storage_paths", "Fill in each Reference's storage path in its corpus.", False, True),
    ("backfill-feed-keys", "Maintain", _COMMANDS + "references_backfill_feed_keys", "Fill in the feed key of each Reference.", False, True),
    ("backfill-medium", "Maintain", _COMMANDS + "references_backfill_medium", "Fill in the medium of each Reference.", False, True),
    ("backfill-monitor-deliveries", "Maintain", "monitor_delivery_backfill:references_backfill_monitor_deliveries", "Copy each delivery's monitor and details onto its Reference.", False, True),
    ("backfill-public-fields", "Maintain", _COMMANDS + "references_backfill_public_fields", "Fill in the public fields of each Reference.", False, True),
    ("backfill-publication-dates", "Maintain", "reference_curation:references_backfill_publication_dates", "Fill in each Reference's publication date.", False, True),
    ("backfill-reviewed-feed-key", "Maintain", _COMMANDS + "references_backfill_reviewed_feed_key", "Fill in the reviewed feed key of each Reference.", False, True),
    ("backfill-vote-details", "Maintain", "reference_vote_backfill:references_backfill_vote_details", "Copy each Reference's vote details to its record.", False, True),
    ("backfill-word-index", "Maintain", _COMMANDS + "references_backfill_word_index", "Rebuild the word index of each Reference.", False, True),
))
# --- end references operator commands ---

FORMER = (
    Former("references text", ("references read-text",)),
    Former("references decide", ("references approve", "references reject")),
    Former("references set-stars", ("references set-rating",)),
    Former("references concept-search", ("knowledge concepts search",)),
    Former("references concept-get", ("knowledge concepts show",)),
    # --- references operator commands (legacy-routes slice) ---
    Former("references register", ("references add-to-local-pod",)),
    Former("references link", ("references link-reference", "references link-concept", "references create-concept")),
    Former("references check-links", ("references list-link-problems",)), Former("references auto-accept", ("references accept-automatically",)),
    Former("references auto-section", ("references assign-sections-automatically",)), Former("references promote", ("references promote-to-article",)),
    Former("references duplicates", ("references list-duplicates",)), Former("references audit", ("references audit-relevance",)),
    Former("references label", ("references add-label",)), Former("references unlabel", ("references remove-label",)), Former("references labels", ("references list-labels",)),
    Former("references summaries", ("references show-summary",)), Former("references summarize", ("references refresh-summary",)),
    Former("references summarize-batch", ("references summarize-corpus",)), Former("references summary-cleanup-legacy", ("references delete-legacy-summaries",)),
    Former("references quality", ("references curate-quality",)), Former("references title-subtitle", ("references resolve-subtitles",)),
    Former("references find-fetch-url-text", ("references fetch-source-documents",)), Former("references find-fetch-pdf-queue", ("references fetch-queued-pdf-sources",)),
    Former("references find-discover-citation-led", ("references discover-cited-sources",)), Former("references find-resolve-citation-stubs", ("references resolve-citation-stubs",)),
    Former("references process-fetch-url-text", ("references extract-text",)), Former("references process-fetch-pdf-queue", ("references extract-queued-pdf-text",)),
    Former("references process-extract-text-now", ("references extract-text-now",)), Former("references process-attach-extracted-text", ("references attach-extracted-text",)),
    Former("references process-filter-text", ("references filter-extracted-text",)), Former("references process-generate-metadata", ("references generate-metadata-from-text",)),
    Former("references process-recount-citation-counts", ("references recount-citations",)), Former("references process-dedupe-identifiers", ("references merge-duplicate-identifiers",)),
    Former("references process-status", ("references show-process-status",)), Former("references process-create-accession-assignments", ("references create-accession-assignments",)),
    Former("references process-accession-now", ("references run-accession-now",)), Former("references doi-backfill-now", ("references backfill-doi-now",)),
    Former("references identifier-backfill-now", ("references backfill-identifiers-now",)),
    Former("references request-delegation", (), "was retired with the delegated curation relay."),
    # --- end references operator commands ---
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
    """The captured text, preceded by what a reviewer needs to trust it (the lines references read-text prints)."""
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


@tolerant
def _link_reference(result: dict, arguments: dict) -> list[str]:
    """The two rows a link between two References prints."""
    return [f"references\tlink-reference\t{result['reference']}\t{result['predicate']}\t{result['to']}\twrite",
            f"references\tlink-reference\t{result.get('outcome')}\t{result.get('relationId')}"]


TEXT_RENDERERS = {"references show": _show, "references read-text": _read_text, "references link-reference": _link_reference}
