"""The ``papyrus system`` commands (PPY-7f1d9e, PPY-388a28): deployments, costs, corpora, site settings and the search document.

Four reads, for the site's admin group over the hosted tools. Every other command is an operator command that runs only on the command line with AWS
credentials (``papyrus --auth iam system ...``) and hands its flags to the command it replaced (``system_cli.py``); ``--help`` on each prints that command's flags.
"""
from . import tolerant
from ..command_registry import CLI_ANY, OPERATOR_WRITE, SYSTEM_READ, Former, Group, Verb
from ._wrapped import wrapped

GROUP = Group("system", "System & Navigation", "Deployments, costs and site settings.", ("Inspect", "Operate"), {
    "deployments": "Builds and deploys of the CMS, reader and staging sites.",
    "costs": "What the site's AI work costs.",
    "corpora": "The site's corpora and their catalogs.",
    "config": "The site's deployed configuration and settings.",
    "pages": "Rendering, projecting and checking the site's pages.",
    "content": "Content maintenance: imports, exports, conversions and backfills.",
    "site": "Copying a whole site, and its Google sign-in secrets.",
    "search-document": "The derived document that stories and references list and search read.",
    "messages": "Message maintenance: imports, exports and backfills.",
    # --- operator and session groups (PPY-6326a5) ---
    "analysis": "Corpus analysis profiles, reindex runs and the entity graph.",
    "cyclotron": "Examples and promotion checks for the Cyclotron classifiers.",
    "account": "The AWS account definition: plan, apply and the stacks file.",
    "newsroom": "Holding a newsroom for a move: refuse every write, then lift the hold.",
    # --- end operator and session groups ---
}, cli_migrated=True)

ADMIN = "For the site's admin group over the hosted tools; on the command line it runs with whatever credentials you have."
OPERATOR = "Operator command: runs on the command line only, with AWS credentials (papyrus --auth iam). Add --help for its flags."


def _operator(sub: str, verb: str, function: str, summary: str, stage: str = "Operate", *, writes: bool, local: str = "", local_with: str = "",
              cloud_with: tuple[str, ...] = ()) -> Verb:
    """``local`` is a sentence for the help text saying when the command runs on this machine alone (``local_with``, without any of ``cloud_with``)."""
    return wrapped("system", verb, f"system_cli:{function}", stage, summary, f"{summary} {OPERATOR}{(' ' + local) if local else ''}", "--help", sub_noun=sub,
                   lane=OPERATOR_WRITE, writes=writes, note="", local_with=local_with, cloud_with=cloud_with)


AUTH_IAM = "Writes to the site, so it runs on the command line only, with AWS credentials (papyrus --auth iam)."
SIGNED_IN = "Runs on the command line only, signed in with papyrus login or with AWS credentials (papyrus --auth iam). Add --help for its flags."


def _wrapped(sub: str, verb: str, function: str, summary: str, lane: str, stage: str, example: str = "", *, writes: bool, before_site_checks: bool = False) -> Verb:
    """A command-line verb of ``system <sub> <verb>`` that passes the words after it, unparsed, to the function it always ran (``--help`` prints its usage table entry)."""
    iam = lane == OPERATOR_WRITE
    return wrapped("system", verb, function, stage, summary, f"{summary} {AUTH_IAM if iam else SIGNED_IN}", examples=(example or f"papyrus {'--auth iam ' if iam else ''}system {sub} {verb} --help",),
                   sub_noun=sub, lane=lane, writes=writes, note="", before_site_checks=before_site_checks)


# --- operator and session groups (PPY-6326a5): analysis, cyclotron, account and the Google secrets of a site repository ---
OPERATOR_AND_SESSION_VERBS: tuple[Verb, ...] = (
    _wrapped("analysis", "list-profiles", "analysis_profiles:analysis_profiles", "List the corpus analysis profiles.", CLI_ANY, "Inspect", example="papyrus system analysis list-profiles --json", writes=False, before_site_checks=True),
    _wrapped("analysis", "validate-profiles", "analysis_profiles:validate_analysis_profiles", "Check that the analysis profiles file is valid.", CLI_ANY, "Inspect", writes=False, before_site_checks=True),
    _wrapped("analysis", "preview-reindex", "analysis_commands:analysis_reindex_plan", "Show what a reindex of a corpus would run, and write nothing.", CLI_ANY, "Inspect",
             example="papyrus system analysis preview-reindex --profile reference-entity-graph --corpus-key news", writes=False),
    _wrapped("analysis", "check-entity-graph-run", "analysis_commands:analysis_entity_graph_preflight", "Check that an entity graph run has everything it needs.", CLI_ANY, "Inspect", writes=False),
    _wrapped("analysis", "list-graph-artifacts", "analysis_commands:analysis_graph_artifacts", "List the imported graph artifacts, newest first.", CLI_ANY, "Inspect", writes=False),
    _wrapped("analysis", "check-entity-graph", "analysis_commands:analysis_doctor_entity_graph", "Check the entity graph against the accepted References.", CLI_ANY, "Inspect", writes=False),
    _wrapped("analysis", "create-reindex-assignment", "analysis_commands:analysis_create_reindex_assignment", "Create the Assignment that runs a reindex.", OPERATOR_WRITE, "Operate", writes=True),
    _wrapped("analysis", "run-profile", "analysis_commands:analysis_run_now", "Run one analysis profile now.", OPERATOR_WRITE, "Operate",
             example="papyrus --auth iam system analysis run-profile --profile reference-entity-graph", writes=True),
    _wrapped("analysis", "run-assignment", "analysis_commands:analysis_execute_assignment", "Run an analysis Assignment.", OPERATOR_WRITE, "Operate", writes=True),
    _wrapped("analysis", "publish-graph-snapshot", "analysis_commands:analysis_publish_graph_snapshot", "Publish an extraction snapshot as a graph artifact.", OPERATOR_WRITE, "Operate", writes=True),
    _wrapped("analysis", "import-graph-artifact", "analysis_commands:analysis_import_graph_artifact", "Import a graph artifact into the site's Concepts and relations.", OPERATOR_WRITE, "Operate", writes=True),
    _wrapped("cyclotron", "export-priming", "priming_export:cyclotron_export_priming", "Export a publication's editor labels as priming JSON Lines.", CLI_ANY, "Operate", writes=False),
    _wrapped("cyclotron", "export-examples", "learning_classifiers_commands:cyclotron_export_examples", "Export the decisions people made as labeled examples for a classifier.", CLI_ANY, "Operate", writes=False),
    _wrapped("cyclotron", "evaluate-promotion", "learning_classifiers_commands:cyclotron_evaluate_promotion", "Check whether a trained classifier version may be promoted.", CLI_ANY, "Operate", writes=False),
    _wrapped("account", "plan", "papyrus.account.cli:plan_command", "Read the live AWS account against its definition; report drift.", CLI_ANY, "Inspect", writes=False, before_site_checks=True),
    _wrapped("account", "apply", "papyrus.account.cli:apply_command", "Plan the account; this version reports changes and applies none.", CLI_ANY, "Operate", writes=False, before_site_checks=True),
    _wrapped("account", "write-stacks-file", "papyrus.account.cli:write_stacks_file_command", "Write infra/stacks.json, the deployer's config, from the definition.", CLI_ANY, "Operate", writes=False, before_site_checks=True),
    _wrapped("site", "set-google-secrets", "papyrus.operator.site_google_secrets:set_google_secrets_command", "Store a site's Google sign-in client id and secret.", CLI_ANY, "Operate", writes=True, before_site_checks=True),
    _wrapped("site", "check-google-secrets", "papyrus.operator.site_google_secrets:check_google_secrets_command", "Check a site's Google sign-in client id and secret.", CLI_ANY, "Inspect", writes=False, before_site_checks=True),
    wrapped("system", "hold", "papyrus_content.newsroom_hold_commands:newsroom_hold_command", "Operate", "Hold a newsroom for a move, lift the hold, or say whether it is held.",
            "Put a newsroom on hold (hold on), lift it (hold off) or report it (hold status). While it is held every write to the backend's tables and buckets is refused with a plain message "
            "and reading and the public pages keep working; the console shows a banner. Works on any release, because the hold is a Deny statement set from outside the stack. "
            "Runs on the command line only, with AWS credentials for the site's account (--profile, --expect-account); --outputs stack:NAME names the backend's root stack. Add --help for its flags.",
            examples=("papyrus system newsroom hold status --outputs stack:amplify-example-main-branch --expect-account ACCOUNT",), sub_noun="newsroom", lane=CLI_ANY, writes=True, note="",
            before_site_checks=True),
)
# --- end operator and session groups ---

VERBS: tuple[Verb, ...] = OPERATOR_AND_SESSION_VERBS + (
    Verb("system:deployments-status", "system", "status", "Inspect", "Show the recent build and deploy jobs.",
         f"Show the recent jobs of each configured build: the CMS, the reader and the staging build, each with status, kind, commit and times. --limit sets how many jobs to show per build (1 to 20, default 5). {ADMIN}",
         ("papyrus system deployments status", "papyrus system deployments status --limit 10"), sub_noun="deployments", lane=SYSTEM_READ),
    Verb("system:costs-summary", "system", "summary", "Inspect", "Show what the site's AI work has cost this day, week and month.",
         f"Show the AI spend of the site in the current budget cycles: dollars, calls, calls with no price on file (a total with any is partial) and whether runs are halted and why. --period shows one cycle; "
         f"--responsibility shows one agent's spend. {ADMIN}", ("papyrus system costs summary", "papyrus system costs summary --period week --responsibility rating"), sub_noun="costs", lane=SYSTEM_READ),
    Verb("system:corpora-status", "system", "status", "Inspect", "Show each corpus, its catalog file and whether it matches the records.",
         f"Show the site's corpora: role, item count, the catalog file in storage (exists, size, when it changed) and any issue (a catalog file that is missing, cannot be read, or lists a different number of items than the records). "
         f"--corpus-key shows one. {ADMIN}", ("papyrus system corpora status", "papyrus system corpora status --corpus-key mom"), sub_noun="corpora", lane=SYSTEM_READ),
    Verb("system:config-show", "system", "show", "Inspect", "Show the site's deployed configuration and settings.",
         f"Show what the site was deployed with (publication, tenant, versions, which MCP features are on), its editorial settings (checks on or off, languages) and its publish approval setting. {ADMIN}",
         ("papyrus system config show",), sub_noun="config", lane=SYSTEM_READ),
    _operator("pages", "rerender", "pages_rerender", "Rebuild pages from the deployed hooks, then purge what was written.", "Operate", writes=True),
    _operator("pages", "project", "pages_project", "Project the site's pages from the content store.", writes=True,
              local="With --from-dir DIR (and no --bucket) it projects a folder of content into --out DIR on this machine and needs no AWS credentials.",
              local_with="--from-dir", cloud_with=("--bucket",)),
    _operator("pages", "inspect", "pages_inspect", "Compare a page's record, its stored page and what the edge serves.", writes=False),
    _operator("pages", "update-live", "pages_update_live", "Re-project one Story, purge its pages and check the live page.", writes=True),
    _operator("pages", "create-renditions", "pages_create_renditions", "Create image renditions (sizes) for stored pictures.", writes=True),
    _operator("deployments", "start-rebuild", "deployments_start_rebuild", "Start an Amplify rebuild of the reader or staging site.", writes=True),
    _operator("deployments", "upload-preview", "deployments_upload_preview", "Upload a built preview folder to the preview bucket.", writes=True),
    _wrapped("config", "start-spime-history", "spime_settings:start_command", "Record when this site starts showing detailed story history.", OPERATOR_WRITE, "Operate", writes=True),
    _wrapped("config", "set-spime-mode", "spime_settings:set_mode_command", "Set site-wide story history to off, published or full.", OPERATOR_WRITE, "Operate", writes=True),
    _operator("config", "set-publish-approval", "config_set_publish_approval", "Set whether publishing needs a person's approval.", writes=True),
    _operator("config", "check-access", "config_check_access", "Check that the site's GraphQL API and the AWS identity can be reached.", writes=False),
    _operator("config", "check-schema", "config_check_schema", "Check that a GraphQL type has the named fields.", writes=False),
    _operator("content", "list-published", "content_list_published", "List the published articles.", writes=False),
    _operator("content", "seed-edition", "content_seed_edition", "Seed an edition's content.", writes=True),
    _operator("content", "backfill-body-attachments", "content_backfill_body_attachments", "Backfill the body attachments of item versions.", writes=True),
    _operator("content", "scrub-inline-bodies", "content_scrub_inline_bodies", "Remove inline bodies that are stored as attachments.", writes=True),
    _operator("content", "derive-markus", "content_derive_markus", "Derive the Markus intermediate form of a Markdown file.", writes=False),
    _operator("content", "import-markus", "content_import_markus", "Import Markus files as items.", writes=True),
    _operator("content", "export-published", "content_export_published", "Export the published items as Markus files.", writes=False),
    _operator("content", "copy-backend", "content_copy_backend", "Copy one backend's content to another.", writes=True),
    _operator("content", "convert-bodies", "content_convert_bodies", "Convert stored bodies to the current format.", writes=True),
    _operator("content", "adopt-tenant-data", "content_adopt_tenant_data", "Adopt rows written before tenants into a tenant.", writes=True),
    _operator("content", "backfill-tenant-id", "content_backfill_tenant_id", "Stamp the tenant id on rows written without one.", writes=True),
    _operator("content", "convert-guideline-files", "content_convert_guideline_files", "Convert the writing guidelines to guideline files, once.", writes=True),
    _operator("corpora", "check-local", "corpora_check_local", "Check a corpus's local folder and storage against the steering config.", writes=False),
    _operator("corpora", "bootstrap-worker", "corpora_bootstrap_worker", "Print what a worker needs to start on a corpus.", writes=False),
    _operator("corpora", "sync-from-cloud", "corpora_sync_from_cloud", "Copy a corpus from storage to this machine.", writes=True),
    _operator("corpora", "sync-to-cloud", "corpora_sync_to_cloud", "Copy a corpus from this machine to storage.", writes=True),
    _operator("site", "copy", "site_copy", "Copy a whole site.", writes=True),
    wrapped("system", "rebuild", "search_document.cli:command", "Operate", "Build the search document from the Stories and References that exist.",
         "Build the search document that stories list, stories search, references list and references search read. Run it once on a site after the deploy "
         "that adds the document, and again to repair it; the document is derived data, so a rebuild never loses anything. It previews by default and "
         "writes only with --write. --kind stories, references or all (the default) limits what is built; --corpus-key KEY[,KEY] limits the References to "
         "those corpora (the default is every corpus of the site); --no-text leaves out the captured text of References. Needs AWS credentials.",
         examples=("papyrus system search-document rebuild", "papyrus system search-document rebuild --kind stories --write"),
            sub_noun="search-document", lane=OPERATOR_WRITE, writes=True, note=""),
)

# --- remaining editorial groups (PPY-e509d3): maintenance that ran as the old sections, messages, home-page, batch and publication groups. Each passes the words after it,
# unparsed, to the function it always ran, on either lane (signed in with papyrus login, or AWS credentials); backfill-feed-fields and backfill-operational-indexes need AWS credentials to write. ---
def _maintenance(sub: str, verb: str, function: str, summary: str, help_text: str, example: str = "", *, writes: bool) -> Verb:
    return wrapped("system", verb, function, "Operate", summary, help_text, example, sub_noun=sub, lane=CLI_ANY, writes=writes)


_NEWSROOM = "newsroom_commands:"
_MESSAGES = "messages_commands:"
_DRY_RUN = "It writes unless --dry-run is given."
VERBS += (
    _maintenance("content", "recount-newsroom-summary", f"{_NEWSROOM}newsroom_recount_summary", "Recount the newsroom summary from the records.",
                 f"Usage: [--dry-run] [--json]. Recounts the newsroom summary record from the Corpora, Categories, Concepts, References and Messages the site holds. {_DRY_RUN}", "--dry-run", writes=True),
    _maintenance("content", "backfill-feed-fields", f"{_NEWSROOM}newsroom_backfill_feed_fields", "Write the feed keys on records that predate them.",
                 f"Usage: [--dry-run] [--json]. Run once after the deploy that adds the feeds. {_DRY_RUN} A write needs AWS credentials (papyrus --auth iam); a dry run works signed in.", "--dry-run", writes=True),
    _maintenance("content", "backfill-public-id-claims", "public_id_claims:backfill_public_id_claims", "Claim the public id of every published Story.",
                 f"Usage: [--dry-run] [--json]. Writes the PublicIdClaim row of each published Story's public id, computed or pinned, so a publish can refuse an id another Story holds without reading the published Stories. Run once on each site after the deploy that adds the PublicIdClaim table; a clash (two Stories with one public id) is reported and never overwritten, and the command exits 1. {_DRY_RUN}", "--dry-run", writes=True),
    _maintenance("content", "backfill-operational-indexes", f"{_NEWSROOM}newsroom_backfill_operational_indexes", "Write the operational index keys on Assignments and import runs.",
                 f"Usage: [--dry-run] [--json]. Run once after the deploy that adds the indexes. {_DRY_RUN} A write needs AWS credentials (papyrus --auth iam); a dry run works signed in.", "--dry-run", writes=True),
    _maintenance("content", "prune-attachments", f"{_NEWSROOM}newsroom_prune_attachments", "Remove stored payloads whose owner record is gone.",
                 f"Usage: [--bucket B] [--prefix newsroom/payloads/] [--dry-run] [--json]. {_DRY_RUN}", "--dry-run", writes=True),
    _maintenance("messages", "repair-status", f"{_NEWSROOM}newsroom_repair_message_status", "Give Messages that have no status the active status.",
                 f"Usage: [--status active] [--max-scan N] [--dry-run] [--json]. {_DRY_RUN}", "--dry-run", writes=True),
    _maintenance("messages", "export-legacy-comments", f"{_MESSAGES}messages_export_legacy_comments", "Export the legacy knowledge comments to a file.",
                 "Usage: --output FILE. It reads only.", "--output legacy-comments.json", writes=False),
    _maintenance("messages", "import-legacy-comments", f"{_MESSAGES}messages_import_legacy_comments", "Import legacy knowledge comments as Messages.",
                 f"Usage: --input FILE [--dry-run]. {_DRY_RUN}", "--input legacy-comments.json --dry-run", writes=True),
    _maintenance("messages", "scrub-inline-content", f"{_MESSAGES}messages_scrub_inline_content", "Remove inline content from Messages whose body is stored.",
                 f"Usage: [--message-id ID] [--message-kind KIND] [--max-scan N] [--dry-run]. {_DRY_RUN}", "--dry-run", writes=True),
    _maintenance("messages", "backfill-bodies", f"{_MESSAGES}messages_backfill_message_body", "Store the body of Messages that keep it inline.",
                 f"Usage: [--message-id ID] [--message-kind KIND] [--max-scan N] [--dry-run]. {_DRY_RUN}", "--dry-run", writes=True),
    _maintenance("messages", "backfill-note-bodies", f"{_MESSAGES}messages_backfill_note_message_body", "Store the body of note Messages that keep it inline.",
                 f"Usage: [--message-id ID] [--assignment-id ID] [--tavily-only true|false] [--dry-run]. {_DRY_RUN}", "--dry-run", writes=True),
    _maintenance("messages", "convert-insights-to-notes", f"{_MESSAGES}messages_migrate_insights_to_notes", "Convert legacy insight Messages and relations to notes.",
                 f"Usage: [--dry-run]. {_DRY_RUN}", "--dry-run", writes=True),
    _maintenance("pages", "write-home-page-snapshot", "home_page.commands:home_page_snapshot", "Write the home page's data file of accepted and recommended References.",
                 "Usage: [--site KEY] [--site-bucket B | --out DIR] [--static-dir DIR] [--auth user|iam] [--amplify-outputs FILE] [--dry-run] [--json]. Writes the file only when it changed and "
                 "then re-renders the pages that read it; --dry-run prints the counts, the size and the exact keys it would write. A write needs --static-dir with the site's projection.json.",
                 "--static-dir web/static --dry-run", writes=True),
    _maintenance("corpora", "register-catalog-in-batches", "batch_commands:register_catalog_batches", "Register a catalog's References in batches.",
                 f"Usage: --corpus-key KEY [--config FILE] [--dry-run] and the other flags it always took. {_DRY_RUN}", "--corpus-key mom --dry-run", writes=True),
    _maintenance("corpora", "enrich-references-in-batches", "batch_commands:run_post_ingestion_enrichment_batches", "Run the post-ingestion enrichment over a corpus in batches.",
                 f"Usage: --corpus-key KEY [--dry-run] and the other flags it always took. {_DRY_RUN}", "--corpus-key mom --dry-run", writes=True),
    _maintenance("site", "create-publication", "publication:publication_init_command", "Create a publication's corpus if the site has none.",
                 "Usage: --key KEY --name NAME. Creates the publication's canonical corpus, or says it exists.", "--key my-publication --name \"My Publication\"", writes=True),
)
# --- end remaining editorial groups ---

# --- operator and session groups (PPY-6326a5) ---
OPERATOR_AND_SESSION_FORMER: tuple[Former, ...] = (
    Former("analysis", (), "moved to papyrus system analysis; run papyrus system analysis --help."),
    Former("analysis profiles", ("system analysis list-profiles",)), Former("analysis validate-profiles", ("system analysis validate-profiles",)),
    Former("analysis reindex-plan", ("system analysis preview-reindex",)), Former("analysis preview-reindex", ("system analysis preview-reindex",)),
    Former("analysis create-reindex-assignment", ("system analysis create-reindex-assignment",)), Former("analysis run-now", ("system analysis run-profile",)),
    Former("analysis execute-assignment", ("system analysis run-assignment",)), Former("analysis entity-graph-preflight", ("system analysis check-entity-graph-run",)),
    Former("analysis graph-artifacts", ("system analysis list-graph-artifacts",)), Former("analysis publish-graph-snapshot", ("system analysis publish-graph-snapshot",)),
    Former("analysis import-graph-artifact", ("system analysis import-graph-artifact",)), Former("analysis doctor-entity-graph", ("system analysis check-entity-graph",)),
    Former("analysis test", (), "was removed: it only ran unit tests. Run npm run test:categories or npm run test:identifier-backfill."),
    Former("cyclotron", (), "moved to papyrus system cyclotron."),
    Former("cyclotron export-priming", ("system cyclotron export-priming",)), Former("cyclotron export-examples", ("system cyclotron export-examples",)),
    Former("cyclotron evaluate-promotion", ("system cyclotron evaluate-promotion",)),
    Former("account", (), "moved to papyrus system account."),
    Former("account plan", ("system account plan",)), Former("account up", ("system account apply",)), Former("account render", ("system account write-stacks-file",)),
    Former("site", (), "moved to papyrus system site."),
    Former("site google-secrets", ("system site set-google-secrets", "system site check-google-secrets")),
)
# --- end operator and session groups ---

FORMER: tuple[Former, ...] = OPERATOR_AND_SESSION_FORMER + (
    Former("ops", (), "is gone. Its commands moved to papyrus system and papyrus knowledge; run papyrus system --help."),
        Former("ops content publish", ("stories publish",)), Former("ops content unpublish", ("stories unpublish",)), Former("ops content refresh", ("stories refresh-page",)),
    Former("ops content update-live", ("system pages update-live",)), Former("ops content rerender", ("system pages rerender",)),
    Former("ops content inspect-page", ("system pages inspect",)), Former("ops content project", ("system pages project",)),
    Former("ops content renditions", ("system pages create-renditions",)), Former("ops content rebuild", ("system deployments start-rebuild",)),
    Former("ops content upload-preview", ("system deployments upload-preview",)), Former("ops content publish-gate", ("system config show", "system config set-publish-approval")),
    Former("ops content inspect", ("system config check-access",)), Former("ops content schema-check", ("system config check-schema",)),
    Former("ops content list", ("system content list-published",)), Former("ops content seed-edition", ("system content seed-edition",)),
    Former("ops content backfill-item-body-attachments", ("system content backfill-body-attachments",)),
    Former("ops content scrub-item-inline-body", ("system content scrub-inline-bodies",)), Former("ops content markus-derive", ("system content derive-markus",)),
    Former("ops content import-markus", ("system content import-markus",)), Former("ops content export-published", ("system content export-published",)),
    Former("ops content copy-backend", ("system content copy-backend",)), Former("ops content convert-bodies", ("system content convert-bodies",)),
    Former("ops content adopt-tenant-data", ("system content adopt-tenant-data",)), Former("ops content backfill-tenant-id", ("system content backfill-tenant-id",)),
    Former("ops corpora status", ("system corpora status", "system corpora check-local")), Former("ops corpora worker-bootstrap", ("system corpora bootstrap-worker",)),
    Former("ops corpora sync-from-cloud", ("system corpora sync-from-cloud",)), Former("ops corpora sync-to-cloud", ("system corpora sync-to-cloud",)),
    Former("ops site copy", ("system site copy",)),
    Former("ops categories", (), "moved to papyrus knowledge topics; run papyrus knowledge topics --help."),
    Former("ops relations", ("knowledge concepts import-relation-types", "knowledge concepts backfill-relations", "knowledge concepts list-labels", "knowledge concepts migrate-tags")),
    Former("ops messages", ("system messages export-legacy-comments", "system messages import-legacy-comments", "system messages scrub-inline-content",
                                                                                          "system messages backfill-bodies", "system messages backfill-note-bodies", "system messages convert-insights-to-notes")),
    # --- remaining editorial groups (PPY-e509d3) ---
    Former("sections recount-summary", ("system content recount-newsroom-summary",)), Former("sections backfill-feed-fields", ("system content backfill-feed-fields",)),
    Former("sections backfill-operational-indexes", ("system content backfill-operational-indexes",)), Former("sections prune-attachments", ("system content prune-attachments",)),
    Former("sections repair-message-status", ("system messages repair-status",)),
    Former("messages", (), "is gone. Its maintenance commands are papyrus system messages; the form submission list and handled marks are papyrus reviews list-submissions and mark-submission-handled."),
    Former("messages export-legacy-comments", ("system messages export-legacy-comments",)), Former("messages import-legacy-comments", ("system messages import-legacy-comments",)),
    Former("messages scrub-inline-content", ("system messages scrub-inline-content",)), Former("messages backfill-message-body", ("system messages backfill-bodies",)),
    Former("messages backfill-note-message-body", ("system messages backfill-note-bodies",)), Former("messages migrate-insights-to-notes", ("system messages convert-insights-to-notes",)),
    Former("home-page", (), "is gone. Its one command is papyrus system pages write-home-page-snapshot."), Former("home-page snapshot", ("system pages write-home-page-snapshot",)),
    Former("batch", (), "is gone. Its commands are papyrus system corpora register-catalog-in-batches and enrich-references-in-batches."),
    Former("batch register-catalog", ("system corpora register-catalog-in-batches",)), Former("batch enrich-references", ("system corpora enrich-references-in-batches",)),
    Former("publication", (), "is gone. Its one command is papyrus system site create-publication."), Former("publication init", ("system site create-publication",)),
    # --- end remaining editorial groups ---
)


@tolerant
def _deployments(result: dict, arguments: dict) -> list[str]:
    lines: list[str] = []
    for target in result["targets"]:
        lines.append(f"{target['target']}  app {target['appId']}  branch {target['branch']}")
        lines += [f"  {job['jobId']}  {job['status']}  {job['jobType']}  {job['startTime'] or '-'}  {job['commitMessage']}" for job in target["jobs"]]
    return lines


@tolerant
def _costs(result: dict, arguments: dict) -> list[str]:
    lines = [f"{result['scope']} for {result['tenant']}"]
    lines += [f"  {cycle['period']:5} since {cycle['cycleStart']}  ${cycle['usd']}  {cycle['calls']} calls" + (f"  partial: {cycle['unpricedCalls']} calls have no price" if cycle["partial"] else "") for cycle in result["cycles"]]
    lines.append(f"halted: {result['halted']}" if result["halted"] else "not halted")
    return lines


TEXT_RENDERERS = {"system deployments status": _deployments, "system costs summary": _costs}
