"""The ``papyrus references`` commands."""
from typing import NamedTuple

from ._text import tolerant
from ..command_registry import CLI_ANY, OPERATOR_WRITE, Group, Positional, Verb, ID, REV_FLAGS, STALE
from ._wrapped import wrapped

INSTRUCTION_HELP = ("When a person asked for this, --on-instruction-of names them and --quote gives their words: with both, the decision counts as that person's, so it teaches the Cyclotron. "
                    "Both are optional; without them an agent's decision on the hosted tools is its own and teaches nothing.")

GROUP = Group("references", "Daily & Discovery", "Sources the newsroom has collected, to accept or reject.", ("Discover", "Curate", "Links", "Intake", "Text & metadata", "Classify & prove", "Maintain"), cli_migrated=True, sub_nouns={"text": "A Reference's captured text.", "concepts": "The Concepts a Reference is tagged with.", "related": "The References a Reference is linked to.", "uploads": "Upload addresses for a Reference's PDF."})

VERBS: tuple[Verb, ...] = (
    Verb("references:show", "references", "show", "Discover", "Read one Reference with its version-id and revision.",
         "Read a current Reference: its title, source address, star rating, curation status, section, the Cyclotron's prediction and the progress of its intake (capture and prediction). The version-id and revision it prints are what approve, reject, set-rating, clear-rating and set-section must quote.",
         ("papyrus references show ref-123",), positionals=(ID,), view="reference"),
    # --- references curation (PPY-617c64) ---
    Verb("references:text-show", "references", "show", "Discover", "Read a slice of a Reference's captured text.",
         "Read the text the newsroom captured for a Reference, a slice at a time. --offset is where to start (default 0) and --length how many characters to return (1 to 50000, default 20000). "
         "The answer says the total length, whether the capture was cut short, and the offset to pass next. A Reference with no captured text says so.",
         ("papyrus references text show ref-123", "papyrus references text show ref-123 --offset 20000 --length 20000"), positionals=(ID,), sub_noun="text"),
    Verb("references:uploads-create", "references", "create", "Text & metadata", "Ask for an upload address for a Reference's PDF.",
         "Ask for a private upload address for one PDF of a Reference. Give the file's --filename, its length in --bytes (at most 8 MB) and its --sha256. The answer has the address, the headers to send "
         "with it, and an upload id; the address is good for ten minutes and for exactly that length. PUT the file there, then run references attach-pdf --upload. On the command line, "
         "references attach-pdf --file does all of this.",
         ("papyrus references uploads create ref-123 --filename report.pdf --bytes 2097152 --sha256 0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a",),
         positionals=(ID,), flags={"byteSize": "bytes"}, sub_noun="uploads", sign_in_only=True),
    Verb("references:attach-pdf", "references", "attach-pdf", "Text & metadata", "Attach a PDF to a Reference and use its full text.",
         "Store a PDF as an attachment of the Reference and replace its captured text with the PDF's full text, read by the same extractor as the newsroom's Upload PDF button, with the same size limit "
         "(8 MB), editors-only permission and tenant check. Give --upload, the upload id from references uploads create after you put the file to its address. On the command line, --file PATH "
         "instead takes the PDF from this machine and does the whole thing in one command. --dry-run checks the file and the Reference and changes nothing. A file that is not a PDF, or has no "
         "text (a scan), is refused and its upload deleted. Read the result with references text show.",
         ("papyrus references attach-pdf ref-123 --upload reference-pdf-upload-...", "papyrus references attach-pdf ref-123 --file report.pdf", "papyrus references attach-pdf ref-123 --file report.pdf --dry-run"),
         positionals=(ID,), flags={"dryRun": "dry-run"}, cli_flags={"file": "file"}, local_inputs=("file",), sign_in_only=True),
    Verb("references:create", "references", "create", "Curate", "Add a source by its address; it is approved at once.",
         "Add a web address as a Reference. A source added by hand is approved at once and never waits in the pending queue; --stars also rates it (1 to 5) and --section files it in a section (a title, slug or id). "
         "--title and --rationale are required: say what the source is and why it belongs. An address that is already a Reference is not added twice; if it was waiting for approval it is approved. "
         "An address a person already rejected stays rejected and the answer says so; use references approve to reverse that. The answer says the source is manual. It returns as soon as the Reference is recorded and approved; its text capture, preview and prediction continue on the site, and references show prints their progress.",
         ('papyrus references create https://example.org/report --title "City budget report" --rationale "Primary source for the budget story" --stars 4 --section security',),
         positionals=(Positional("url", "url"),)),
    Verb("references:approve", "references", "approve", "Curate", "Accept a Reference into the newsroom's sources.",
         f"Accept the Reference. {STALE} --note records why. {INSTRUCTION_HELP}",
         ('papyrus references approve ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Primary source"',
          'papyrus references approve ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Primary source" --on-instruction-of "Ada Editor" --quote "Accept the obvious ones"'), positionals=(ID,), flags=REV_FLAGS, fixed={"decision": "accept"}),
    Verb("references:reject", "references", "reject", "Curate", "Reject a Reference, with a reason.",
         f"Reject the Reference. {STALE} --note is the reason and is required; --reason-code files it under one of the standard reasons (its allowed values are in the usage line). "
         "A person's rejection wins over an agent's star: a star from an agent on the hosted tools is saved but leaves the Reference rejected, while a person's own star accepts it again (rating a Reference approves it). "
         f"{INSTRUCTION_HELP}",
         ('papyrus references reject ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Off topic" --reason-code out_of_scope',), positionals=(ID,), flags=REV_FLAGS,
         fixed={"decision": "reject"}, required=("note",)),
    Verb("references:set-rating", "references", "set-rating", "Curate", "Rate a Reference from 1 to 5 stars.",
         f"Set a Reference's star rating. Rating a Reference approves it: a star on a pending, rejected or archived Reference accepts it as the person who rated, a star on an acceptance the router or an agent made confirms it as that person's and keeps its section, and a person's own acceptance is left as it was. "
         f"A star from an agent on the hosted tools accepts a pending or archived Reference or one a machine rejected, leaves any acceptance as it was, and never overrides a rejection a person made: the rating is saved and the Reference stays rejected. {INSTRUCTION_HELP} {STALE}",
         ("papyrus references set-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --stars 4",), positionals=(ID,), flags=REV_FLAGS),
    Verb("references:clear-rating", "references", "clear-rating", "Curate", "Remove a Reference's star rating.",
         f"Clear a Reference's star rating, leaving it unrated. Its approval is not changed. {STALE}",
         ("papyrus references clear-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z",), positionals=(ID,), flags=REV_FLAGS),
    Verb("references:set-section", "references", "set-section", "Curate", "Set or clear an accepted Reference's section.",
         f"Put an accepted Reference in a section, named by its title, its slug or its id, or remove it from its section with --clear. Give one of --section and --clear. The approval, note and star rating are not changed. {STALE}",
         ("papyrus references set-section ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --section security", "papyrus references set-section ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --clear"),
         positionals=(ID,), flags=REV_FLAGS),
    Verb("references:concepts-link", "references", "link", "Links", "Tag a Reference with an accepted Concept.",
         "Tag the Reference with a Concept that already exists, named exactly by its node key, #hashtag, name or alias. A Concept is never created here. The answer says whether the tag was written or was already there, "
         "and whether the Concept has a public page. A tag a person rejected stays rejected unless you pass --reinstate, an editor's decision to accept it again. --note says why.",
         ('papyrus references concepts link ref-123 --concept "city council"',), positionals=(ID,), sub_noun="concepts"),
    Verb("references:concepts-unlink", "references", "unlink", "Links", "Remove a Concept tag from a Reference.",
         "Remove the Concept tag an editor or agent added to the Reference. The tag is rejected, not deleted, so it records who removed it and why (--note) and can be reinstated with concepts link --reinstate. "
         "A tag found by text extraction cannot be removed here; reject it in the newsroom. The answer says removed, or absent when there was no tag.",
         ('papyrus references concepts unlink ref-123 --concept "city council" --note "Not about the council"',), positionals=(ID,), sub_noun="concepts"),
    # --- references operator commands (legacy-routes slice): the editorial link between two References ---
    Verb("references:related-link", "references", "link", "Links", "Link a Reference to another Reference.",
         "Link the Reference to another Reference (--to) with --predicate: how they relate, one of the values in the usage line (the default is the first). --note says why. "
         "Linking the same pair with the same predicate again changes nothing; a link a person rejected stays rejected unless you pass --reinstate. To tag a Reference with a Concept use link-concept; a Concept tag is refused here.",
         ('papyrus references related link ref-123 --to ref-456 --predicate supports --note "Same budget figures"',), positionals=(ID,), flags={"toReference": "to"}, sub_noun="related"),
    # --- end references operator commands ---
)

# --- references operator commands (legacy-routes slice) -------------------------------------------------------------------------------------------
# Command-line commands that pass the words after them, unparsed, to the function they always ran. A command an editor runs signed in is marked cli=True; the rest need
# AWS credentials (papyrus --auth iam). Each is listed as (verb, stage, function, summary), and the function is relative to papyrus_content unless it names its package.
_GROUP_COMMANDS = "papyrus.operator.group_commands:"
_COMMANDS = "references_commands:"


class _Spec(NamedTuple):
    options: dict
    required: tuple[str, ...] = ()
    positionals: tuple[Positional, ...] = ()
    help: str = ""


_TEXT = {"type": "string"}
_SWITCH = {"type": "boolean"}
_COUNT = {"type": "integer", "minimum": 1}
_WHOLE = {"type": "integer", "minimum": 0}
_INTEGER = {"type": "integer"}
_NUMBER = {"type": "number"}
_MANY = {"type": "string", "repeatable": True}
_STATUS_FILTER = {"type": "string", "enum": ["all", "pending", "accepted", "rejected", "archived"]}
_STATUS_OF_ONE = {"type": "string", "enum": ["pending", "accepted", "rejected", "archived"]}

_REFERENCE_SELECTION = {"config": _TEXT, "corpus-key": _TEXT, "reference": _MANY, "external-item-id": _MANY, "status": _STATUS_FILTER, "dry-run": _SWITCH, "limit": _WHOLE}
_CATALOG_FILING = {"catalog": _TEXT, "config": _TEXT, "status": _TEXT, "reason-code": _TEXT, "ingestion-rationale": _TEXT, "note": _TEXT, "actor": _TEXT, "classifier": _TEXT,
                   "skip-existing": _TEXT, "title-subtitle-enrichment": _TEXT, "dry-run": _SWITCH}
_VIDEO_PASS = {"site": _TEXT, "corpus-key": _TEXT, "status": _TEXT, "limit": _COUNT, "pace": {"type": "number", "minimum": 0}}
_CLAIM = {"assignee-key": _TEXT, "assignee": _TEXT, "actor": _TEXT, "claim-ttl-seconds": _INTEGER}
_IDENTIFIER_BACKFILL = {"corpus-key": _TEXT, "config": _TEXT, "types": _TEXT, "run-id": _TEXT, "use-llm": _SWITCH, "only-missing": _TEXT, "llm-model": _TEXT, "llm-reasoning-effort": _TEXT,
                        "persist-sidecars": _TEXT, "progress-every": _INTEGER, "write-chunk-size": _COUNT, "max-count": _INTEGER, "scan-limit": _INTEGER}
_ASSIGNMENT_RUN = {"assignment": _TEXT, "run-id": _TEXT, "max-count": _INTEGER, "scan-limit": _INTEGER, "llm-model": _TEXT}
_CORPUS_BACKFILL = {"site": _TEXT, "corpus-key": _TEXT, "all-corpora": _SWITCH, "write": _SWITCH, "dry-run": _SWITCH}
_SELECTION_BY_CORPUS = {"site": _TEXT, "corpus-key": _TEXT, "dry-run": _SWITCH}
_QUALITY_ACTION = Positional("action", "set|assess|assess-batch|get|list")
_TITLE_ACTION = Positional("action", "resolve|batch|enrich-catalog")

_SPECS = {
    "create-concept": _Spec({"reference": _TEXT, "concept": _TEXT, "display-name": _TEXT, "predicate": _TEXT, "note": _TEXT, "dry-run": _SWITCH}, ("reference", "concept"), (Positional("reference", "REF"),),
                            "Make a Concept and tag a Reference with it: the only way an editor makes a Concept. A Reference is tagged with a Concept by the tagged-with link (--predicate takes the older word for it, too). "
                            "To tag with a Concept that exists use references concepts link; to link two References use references related link. Writes unless --dry-run."),
    "add-to-local-pod": _Spec({"url": _TEXT, "title": _TEXT, "status": _TEXT, "why": _TEXT, "story": _TEXT, "corpus-key": _TEXT, "id": _TEXT, "backend": _TEXT}, ("url", "title"),
                              help="Register a Reference in the local pod only: a developer's Kanbus pod, never a site."),
    "make-catalog": _Spec({"input": _TEXT, "output": _TEXT}, ("input", "output"), help="Turn a text file of URLs into a catalog.json. A local file only; nothing is sent to a site."),
    "prepare-catalog": _Spec({"catalog": _TEXT, "output": _TEXT, "corpus-key": _TEXT, "config": _TEXT}, ("catalog", "output", "corpus-key"),
                             help="Add steering-config defaults to a catalog. Needs a local steering config: do not use it signed in."),
    "create-from-catalog": _Spec(_CATALOG_FILING | {"corpus-key": _TEXT}, ("catalog",),
                                 help="File the catalog's sources as pending References. Safe to re-run: the id comes from the URL. Signed in, every item holds only a source address, an item id, a title, a media type "
                                      "and an ingestion rationale; set PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300. Writes unless --dry-run."),
    "create-from-catalog-split": _Spec(_CATALOG_FILING | {"corpus-key": _TEXT, "research-corpus-key": _TEXT, "news-corpus-key": _TEXT}, ("catalog",),
                                       help="Operator: split a catalog into research and news corpora, then register each. Writes unless --dry-run."),
    "capture-transcripts": _Spec(_VIDEO_PASS | {"dry-run": _SWITCH, "operator": _SWITCH}, help="Read the transcripts of videos that have no captured content and save them, as the signed-in editor (no AWS credentials). "
                                                                           "Run it on a non-cloud connection: YouTube refuses cloud addresses. Writes unless --dry-run."),
    "capture-thumbnails": _Spec(_VIDEO_PASS | {"bucket": _TEXT, "identity-pool-id": _TEXT, "write": _SWITCH},
                                help="Give each video Reference its own thumbnail, copied into the site's media storage and recorded on the Reference, as the signed-in editor (no AWS credentials). "
                                     "Previews by default; --write stores them. Run it on a connection the video platforms answer."),
    "repair-titles": _Spec({"site": _TEXT, "corpus-key": _TEXT, "status": _TEXT, "limit": _COUNT, "pace": {"type": "number", "minimum": 0}, "fetch": _SWITCH, "write": _SWITCH},
                           help="Give References whose title is a web address the page's real title, as the signed-in editor (no AWS credentials). Previews by default; --write records titles already "
                                "stored with the Reference; --fetch, with --write, reads the pages of the rest."),
    "discover-cited-sources": _Spec({"config": _TEXT, "anchor-corpus-key": _TEXT, "corpus-key": _TEXT, "query": _MANY, "run-id": _TEXT, "from-year": _WHOLE, "to-year": _WHOLE,
                                     "anchor-limit": _COUNT, "feed-limit": _COUNT, "output": _TEXT}),
    "fetch-source-documents": _Spec(_REFERENCE_SELECTION | {"actor": _TEXT, "max-count": _COUNT, "force": _SWITCH, "bucket": _TEXT, "pdf-only": _SWITCH}),
    "fetch-queued-pdf-sources": _Spec(_REFERENCE_SELECTION | {"actor": _TEXT, "max-count": _COUNT, "force": _SWITCH, "bucket": _TEXT, "pdf-only": _SWITCH}),
    "resolve-citation-stubs": _Spec(_REFERENCE_SELECTION | {"max-count": _COUNT, "force": _SWITCH, "promote-external-id": _SWITCH}),
    "retire-citation-stubs": _Spec({"corpus-key": _TEXT, "dry-run": _SWITCH}, ("corpus-key",),
                                   help="Archive, never delete, the pending References the GROBID citation graph created on its own and nobody has touched. Takes one corpus key or a full corpus id. "
                                        "--dry-run prints the counts and writes nothing."),
    "extract-text": _Spec(_REFERENCE_SELECTION | {"actor": _TEXT, "max-count": _COUNT, "force": _SWITCH, "bucket": _TEXT, "model": _TEXT, "pdf-only": _SWITCH, "grobid-url": _TEXT}),
    "extract-queued-pdf-text": _Spec(_REFERENCE_SELECTION | {"actor": _TEXT, "max-count": _COUNT, "force": _SWITCH, "bucket": _TEXT, "model": _TEXT, "pdf-only": _SWITCH, "grobid-url": _TEXT}),
    "extract-text-now": _Spec(_CLAIM | {"corpus-key": _TEXT, "config": _TEXT, "run-id": _TEXT, "stage": _TEXT, "configuration": _TEXT, "force": _SWITCH, "max-workers": _INTEGER, "biblicus-workdir": _TEXT},
                              ("corpus-key",)),
    "attach-extracted-text": _Spec({"corpus-key": _TEXT, "config": _TEXT, "actor": _TEXT, "max-count": _COUNT, "limit": _WHOLE, "dry-run": _SWITCH}, ("corpus-key",)),
    "filter-extracted-text": _Spec(_REFERENCE_SELECTION | {"actor": _TEXT, "max-count": _COUNT, "force": _TEXT, "bucket": _TEXT, "model": _TEXT, "metadata-from-text": _TEXT, "metadata-model": _TEXT},
                                   help="Filter boilerplate out of extracted text. --force and --metadata-from-text each take true or false and are true when left out."),
    "generate-metadata-from-text": _Spec(_REFERENCE_SELECTION | {"max-count": _COUNT, "model": _TEXT, "bucket": _TEXT}),
    "recount-citations": _Spec(_REFERENCE_SELECTION),
    "merge-duplicate-identifiers": _Spec(_REFERENCE_SELECTION | {"force": _SWITCH}),
    "show-process-status": _Spec({"corpus-key": _TEXT, "config": _TEXT, "status": _STATUS_FILTER, "limit": _WHOLE}, ("corpus-key",)),
    "create-accession-assignments": _Spec({"corpus-key": _TEXT, "config": _TEXT, "status": _STATUS_OF_ONE, "actor": _TEXT, "dry-run": _SWITCH}, ("corpus-key",)),
    "run-accession-now": _Spec(_CLAIM | {"reference": _TEXT, "config": _TEXT, "corpus-key": _TEXT, "run-id": _TEXT, "biblicus-workdir": _TEXT, "download-uri": _TEXT, "sync-s3": _SWITCH,
                                         "sync-s3-apply": _SWITCH, "json": _SWITCH}, ("reference",)),
    "backfill-doi-now": _Spec(_IDENTIFIER_BACKFILL | _CLAIM | {"only-missing-doi": _TEXT}, ("corpus-key",)),
    "backfill-identifiers-now": _Spec(_IDENTIFIER_BACKFILL | _CLAIM, ("corpus-key",)),
    "create-doi-backfill-assignment": _Spec(_IDENTIFIER_BACKFILL | {"actor": _TEXT, "only-missing-doi": _TEXT, "dry-run": _SWITCH}, ("corpus-key",)),
    "execute-doi-backfill": _Spec(_ASSIGNMENT_RUN | {"only-missing-doi": _TEXT}, ("assignment",)),
    "create-identifier-backfill-assignment": _Spec(_IDENTIFIER_BACKFILL | {"actor": _TEXT, "dry-run": _SWITCH}, ("corpus-key",)),
    "execute-identifier-backfill": _Spec(_ASSIGNMENT_RUN, ("assignment",)),
    "resolve-subtitles": _Spec({"action": {"type": "string", "enum": ["resolve", "batch", "enrich-catalog"]}, "reference": _TEXT, "corpus-key": _TEXT, "status": _TEXT, "max-count": _INTEGER,
                                "model": _TEXT, "web-search": _TEXT, "only-missing": _TEXT, "scan-limit": _INTEGER, "source-text": _TEXT, "source-text-file": _TEXT, "dry-run": _SWITCH,
                                "refresh": _SWITCH, "summary": _TEXT, "summary-max-tokens": _INTEGER, "refresh-summary": _SWITCH, "persist-local-metadata": _TEXT, "vector-sync": _TEXT,
                                "catalog": _TEXT, "output": _TEXT}, ("action",), (_TITLE_ACTION,),
                               "Split each Reference's title from its subtitle. Name what to do first: resolve one Reference (--reference), batch a corpus (--corpus-key) or enrich-catalog a "
                               "catalog file (--catalog and --output); each needs its own flags and refuses the lines that lack them."),
    "show-summary": _Spec({"reference": _TEXT, "max-tokens": _INTEGER}, ("reference",)),
    "refresh-summary": _Spec({"reference": _TEXT, "max-tokens": _INTEGER, "summary-text": _TEXT, "source-text": _TEXT, "source-text-file": _TEXT, "model": _TEXT, "dry-run": _SWITCH, "refresh": _SWITCH},
                             ("reference",)),
    "summarize-corpus": _Spec({"corpus-key": _TEXT, "budgets": _TEXT, "only-missing": _TEXT, "max-count": _INTEGER, "max-parallel": _INTEGER, "scan-limit": _INTEGER, "model": _TEXT,
                               "dry-run": _SWITCH, "refresh": _SWITCH}, ("corpus-key",)),
    "delete-legacy-summaries": _Spec({"reference": _TEXT, "dry-run": _SWITCH}, ("reference",)),
    "enrich-images": _Spec({"corpus": _TEXT, "limit": _INTEGER, "refresh": _SWITCH, "dry-run": _SWITCH},
                           help="Read each current Reference's source page and store its link-preview image, description and site name as a preview attachment. Writes unless --dry-run."),
    "queue-enrichment": _Spec(_SELECTION_BY_CORPUS,
                              help="Queue one enrich-only request per current Reference whose content is not captured in full, for the References created before every creation path asked for "
                                   "enrichment. Name --site or --corpus-key. A Reference already queued is left alone. --dry-run prints the counts and queues nothing."),
    "accept-linked": _Spec({"corpus-key": _TEXT, "agent": _TEXT, "dry-run": _SWITCH, "json": _SWITCH}, ("corpus-key",),
                           help="Accept every pending Reference that is already linked to a Story, a Concept or another Reference (the rule new links follow on their own). "
                                "--corpus-key takes one key or several separated by commas. Writes unless --dry-run."),
    "promote-to-article": _Spec({"reference": _TEXT, "section": _TEXT, "actor-label": _TEXT, "dry-run": _SWITCH}, ("section",), (Positional("reference", "reference"),),
                                "Save a draft article for a monitor record's Reference. Nothing is published; promoting twice changes nothing. Name the Reference as a word or with --reference."),
    "suggest-links": _Spec({"corpus-id": _TEXT, "reference-id": _TEXT, "dry-run": _SWITCH}, ("corpus-id", "reference-id"),
                           help="Suggest related References and Concepts from the vector index, written as suggested links. Needs PAPYRUS_S3_VECTOR_INDEX_ARN; it fails signed in. "
                                "Editors use stories links suggest and knowledge related list."),
    "accept-automatically": _Spec({"site": _TEXT, "corpus-key": _TEXT, "positive-label": _TEXT, "start-bar": _NUMBER, "floor-bar": _NUMBER, "half-life-votes": _NUMBER, "latency-quantile": _NUMBER, "since": _TEXT, "monitor": _TEXT, "dry-run": _SWITCH}, ("site",)),
    "undo-automatic-acceptance": _Spec({"corpus-key": _TEXT, "since": _TEXT, "reason": _TEXT, "apply": _SWITCH, "agent": _TEXT, "json": _SWITCH}, ("corpus-key", "since", "reason"),
                                       help="Return to pending every Reference the automatic acceptance accepted at or after --since and that nobody has touched since: one whose latest decision is still "
                                            "the Cyclotron's own. It only lists them until you add --apply. Each return is recorded as yours, with --reason, and a Reference an editor accepted, rejected "
                                            "or rated since is left alone. The automatic acceptance does not record which monitor accepted, so the scope is the site's corpus."),
    "teach-site-sections": _Spec({"corpus-key": _TEXT, "tenant": _TEXT, "bucket": _TEXT, "json": _SWITCH}, ("corpus-key",),
                                 help="Teach the site's cyclotron from every Section choice a person made and save its store to the site's bucket, where the section agent reads it. "
                                      "Run it when a site is set up and when its Sections change."),
    "assign-sections-automatically": _Spec({"config": _TEXT, "doctrine": _TEXT, "all": _SWITCH, "worker": _TEXT, "dry-run": _SWITCH, "json": _SWITCH, "corpus-key": _TEXT, "tenant": _TEXT,
                                            "bucket": _TEXT},
                                           help="Give each accepted Reference with no section (and no person's clear) the section the site cyclotron is sure of, by the threshold learned from the "
                                                "approved Section proof. --doctrine is required unless --dry-run; --all reads the whole accepted partition. "
                                                "With --corpus-key and no --config it uses the site's own derived settings, store and proof (the ones the section agent uses), and needs no doctrine."),
    "curate": _Spec({"corpus": _TEXT, "status": {"type": "string", "enum": ["pending", "accepted", "rejected", "archived", "all"]}, "limit": _INTEGER, "force": _SWITCH, "dry-run": _SWITCH,
                     "start-grobid": _SWITCH, "grobid-url": _TEXT, "stages": _TEXT, "only-uncaptured": _SWITCH, "arrived-on": _TEXT, "json": _SWITCH}, ("corpus",)),
    "curate-recent": _Spec({"corpus-key": _TEXT, "reference": _MANY, "since-hours": _INTEGER, "since": _TEXT, "all": _SWITCH, "max-count": _INTEGER, "scan-limit": _INTEGER, "max-parallel": _INTEGER,
                            "model": _TEXT, "summary-max-tokens": _INTEGER, "refresh-summary": _SWITCH, "actor-label": _TEXT, "resume": _TEXT, "dry-run": _SWITCH, "pick-only": _SWITCH,
                            "stages": _TEXT, "only-uncaptured": _SWITCH, "arrived-on": _TEXT, "status": _TEXT, "json": _SWITCH}, ("corpus-key",)),
    "curate-quality": _Spec({"action": {"type": "string", "enum": ["set", "assess", "assess-batch", "get", "list"]}, "reference": _TEXT, "rating": _INTEGER, "min-rating": _INTEGER, "note": _TEXT,
                             "actor-label": _TEXT, "dry-run": _SWITCH, "refresh": _SWITCH, "persist-local-metadata": _TEXT, "model": _TEXT, "source-text": _TEXT, "source-text-file": _TEXT,
                             "corpus-key": _TEXT, "max-count": _INTEGER, "status": _TEXT, "only-missing": _TEXT, "scan-limit": _INTEGER, "limit": _INTEGER}, ("action",), (_QUALITY_ACTION,),
                            "Reference quality curation. Name what to do first: set a rating (--reference, --rating), assess one Reference (--reference), assess-batch a corpus (--corpus-key), "
                            "get a rating (--reference) or list a corpus's ratings (--corpus-key); each needs its own flags and refuses the lines that lack them."),
    "review-curation": _Spec({"reference": _TEXT, "reference-id": _TEXT, "action": _TEXT, "note": _TEXT, "reason-code": _TEXT, "reasonCode": _TEXT, "actor": _TEXT, "section": _TEXT, "section-id": _TEXT},
                             ("action",), help="Review how curation decided a Reference. --action is accept, reject, reopen or archive; name the Reference with --reference (or --reference-id)."),
    "review-classification": _Spec({"relation": _TEXT, "relation-id": _TEXT, "action": _TEXT, "note": _TEXT}, ("action",),
                                   help="Review a classification prediction: --action accept or reject, naming the relation with --relation (or --relation-id)."),
    "decide-relevance": _Spec({"config": _TEXT, "doctrine": _TEXT, "max-count": _INTEGER, "worker": _TEXT, "apply": _SWITCH, "json": _SWITCH, "sample": _INTEGER, "seed": _TEXT,
                               "sample-include-housekeeping": _SWITCH, "sample-list": _TEXT, "sample-manifest": _TEXT},
                              help="Dry run by default: lists the pending References a sweep would decide and makes no model call and no write. --apply runs the sweep and needs --doctrine. "
                                   "--sample N --seed S decides a deterministic spread sample; --sample-manifest writes the draw to a file and --sample-list decides from such a file."),
    "decide-site-sections": _Spec({"config": _TEXT, "doctrine": _TEXT, "sections-file": _TEXT, "tenant": _TEXT, "max-count": _INTEGER, "worker": _TEXT, "apply": _SWITCH, "json": _SWITCH},
                                  help="Dry run by default: lists the pending References a sweep would decide and makes no model call. --apply runs the sweep and needs --doctrine. With --tenant "
                                       "the Sections and the cyclotron are that tenant's own."),
    "queue-predictions": _Spec(_SELECTION_BY_CORPUS,
                               help="Ask the site's cloud Cyclotron for a prediction for every current pending Reference that has none, by queueing one request per Reference. Name --site or "
                                    "--corpus-key. A Reference already queued or predicted is left alone. --dry-run prints the counts and queues nothing."),
    "list-predictions": _Spec({"corpus-key": _TEXT, "status": _TEXT, "limit": _COUNT, "category-set": _TEXT, "config": _TEXT}),
    "audit-relevance": _Spec({"json": _SWITCH}),
    "retire-junk-suggestions": _Spec({"execute": _SWITCH},
                                     help="List the open auto:vector Concept suggestions whose Concept is a bookkeeping node. Writes nothing unless --execute is given; then it marks each one rejected."),
    "export-analysis-manifest": _Spec({"output": _TEXT, "corpus-key": _TEXT, "config": _TEXT}, ("output", "corpus-key")),
    "export-scope-training": _Spec({"output": _TEXT, "corpus-key": _TEXT, "config": _TEXT}, ("output", "corpus-key")),
    "export-relevance-recording": _Spec({"output": _TEXT, "config": _TEXT, "doctrine": _TEXT, "store": _TEXT, "no-explanations": _SWITCH, "optimizer-price": _TEXT, "optimizer-price-source": _TEXT},
                                        ("output",), help="Read the latest store snapshot from the private bucket (or --store) and write the fixture. Makes no model call and writes nothing to Papyrus."),
    "freeze-priming-held-out": _Spec({"proof-id": _TEXT, "output": _TEXT, "size": _INTEGER, "config": _TEXT, "doctrine": _TEXT}, ("proof-id", "output"),
                                     help="Read reviewed References and write a balanced held-out set. Makes no model call and writes nothing to Papyrus. Refuses to overwrite an existing file."),
    "freeze-priming-cross-validation": _Spec({"proof-id": _TEXT, "output": _TEXT, "folds": _INTEGER, "config": _TEXT, "doctrine": _TEXT}, ("proof-id", "output"),
                                             help="Read reviewed References and write stratified folds that hold every labeled review out exactly once. Refuses to overwrite an existing file."),
    "prove-priming": _Spec({"held-out": _TEXT, "teach-from": {"type": "string", "enum": ["reviews", "catalog", "both"]}, "output": _TEXT, "catalog": _TEXT, "list-id": _TEXT, "classifiers": _TEXT,
                            "schedule": _TEXT, "config": _TEXT, "doctrine": _TEXT}, ("held-out", "teach-from", "output"),
                           help="Prove priming helps on the held-out set. --teach-from reviews teaches from the frozen teaching pool, catalog from the accepted priming examples (with --catalog, "
                                "--list-id and --classifiers) and both from reviews first."),
    "prove-priming-cross-validated": _Spec({"folds-file": _TEXT, "output": _TEXT, "schedule": _TEXT, "config": _TEXT, "doctrine": _TEXT}, ("folds-file", "output")),
    "prove-site-sections": _Spec({"proof-id": _TEXT, "output": _TEXT, "folds": _INTEGER, "apply": _SWITCH, "config": _TEXT, "sections-file": _TEXT, "tenant": _TEXT, "corpus-key": _TEXT,
                                  "bucket": _TEXT}, ("proof-id",),
                                 help="Dry run by default: reads the human-placed References, prints the label counts and which classifiers are provable, and makes no model call. "
                                      "--apply calls the configured decision model and writes the report to --output. With --corpus-key and no --config it proves the site's own Sections and, with --apply, "
                                      "saves the report where the section agent reads the site's approved proof."),
    "list-duplicates": _Spec({"format": {"type": "string", "enum": ["text", "json"]}, "groups": _SWITCH, "skip-text-hashes": _SWITCH}),
    "list-link-problems": _Spec({"reference": _TEXT, "corpus-id": _TEXT, "legacy-only": _SWITCH, "json": _SWITCH},
                                help="List Reference concept tags that are not the official shape (the older link word, no public page). Name one Reference with --reference or a corpus with --corpus-id."),
    "add-label": _Spec({"reference": _TEXT, "category": _TEXT, "category-set": _TEXT, "note": _TEXT, "actor": _TEXT, "dry-run": _SWITCH}, ("reference", "category", "category-set", "note")),
    "remove-label": _Spec({"relation": _TEXT, "relation-id": _TEXT, "dry-run": _SWITCH}, help="Remove an authoritative label: name its relation with --relation (or --relation-id)."),
    "list-labels": _Spec({"reference": _TEXT, "category": _TEXT, "category-set": _TEXT, "limit": _COUNT}),
    "backfill-corpus-storage-paths": _Spec({"reference": _MANY, "config": _TEXT, "corpus-key": _TEXT, "mirror-s3": _SWITCH, "dry-run": _SWITCH}),
    "backfill-feed-keys": _Spec({"site": _TEXT, "corpus-key": _TEXT, "all-corpora": _SWITCH, "positive-label": _TEXT, "dry-run": _SWITCH},
                                help="Fill in the feed key of each Reference. Name --site, --corpus-key or --all-corpora. Writes unless --dry-run."),
    "backfill-medium": _Spec(_CORPUS_BACKFILL, help="Fill in the medium of each Reference. Name --site, --corpus-key or --all-corpora. Previews unless --write."),
    "backfill-monitor-deliveries": _Spec({"dry-run": _SWITCH}),
    "backfill-public-fields": _Spec(_CORPUS_BACKFILL, help="Fill in the public fields of each Reference. Name --site, --corpus-key or --all-corpora. Previews unless --write."),
    "backfill-publication-dates": _Spec({"corpus-id": _TEXT, "corpus": _TEXT, "parallel": _COUNT, "dry-run": _SWITCH, "json": _SWITCH},
                                        help="Fill in the publication date of every current Reference of a corpus that has none, from its page. Name the corpus with --corpus-id. Writes unless --dry-run."),
    "backfill-reviewed-feed-key": _Spec({"dry-run": _SWITCH}),
    "backfill-vote-details": _Spec({"human-authors": _TEXT, "dry-run": _SWITCH}),
    "backfill-word-index": _Spec(_CORPUS_BACKFILL | {"word-table": _TEXT, "outputs": _TEXT}, help="Rebuild the word index of each Reference. Name --site, --corpus-key or --all-corpora. Previews unless --write."),
}


def _example(verb: str, positionals: tuple[Positional, ...], options: dict, required: tuple[str, ...]) -> str:
    leading = [f"<{item.label}>" for item in positionals if item.name in required]
    flags = [f"--{name} {'N' if options[name]['type'] in ('integer', 'number') else 'VALUE'}" for name in options
             if name in required and name not in {item.name for item in positionals}]
    return " ".join(["papyrus", "references", verb, *leading, *flags])


def _rows(rows: tuple[tuple, ...]) -> tuple[Verb, ...]:
    verbs = []
    for verb, stage, function, summary, signed_in, writes in rows:
        spec = _SPECS[verb]
        verbs.append(wrapped("references", verb, function, stage, summary, spec.help or summary, lane=CLI_ANY if signed_in else OPERATOR_WRITE, writes=writes,
                             examples=(_example(verb, spec.positionals, spec.options, spec.required),), options=spec.options, positionals=spec.positionals, required=spec.required))
    return tuple(verbs)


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
    ("undo-automatic-acceptance", "Classify & prove", _COMMANDS + "references_undo_auto_accept", "Return to pending what automatic acceptance accepted since a time.", True, True),
    ("teach-site-sections", "Classify & prove", "section_on_accept:references_teach_site_sections", "Teach the site cyclotron from people's Section choices.", False, True),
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
    """The captured text, preceded by what a reviewer needs to trust it (the lines references text show prints)."""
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
    return [f"references\trelated-link\t{result['reference']}\t{result['predicate']}\t{result['to']}\twrite",
            f"references\trelated-link\t{result.get('outcome')}\t{result.get('relationId')}"]


TEXT_RENDERERS = {"references show": _show, "references text show": _read_text, "references related link": _link_reference}
