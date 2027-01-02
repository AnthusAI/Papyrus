"""The ``papyrus system`` commands (PPY-7f1d9e, PPY-388a28): deployments, costs, corpora, site settings and the search document.

Four reads, for the site's admin group over the hosted tools. Every other command is an operator command that runs only on the command line with AWS
credentials (``papyrus --auth iam system ...``) and hands its flags to the command it replaced (``system_cli.py``); ``--help`` on each prints that command's flags.
"""
from . import tolerant
from ..command_registry import CLI_ANY, OPERATOR_WRITE, SYSTEM_READ, Group, Positional, Verb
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
    "authority": "The record of what ran on delegated authority: merges, local change sets, allowed-changes edits and policy changes.",
    "release": "What to prove on a live site after a release.",
    # --- end operator and session groups ---
}, cli_migrated=True)

ADMIN = "For the site's admin group over the hosted tools; on the command line it runs with whatever credentials you have."
OPERATOR = "Operator command: runs on the command line only, with AWS credentials (papyrus --auth iam)."

TEXT = {"type": "string"}
SWITCH = {"type": "boolean"}
WHOLE_NUMBER = {"type": "integer"}
COUNT = {"type": "integer", "minimum": 0}
POSITIVE_COUNT = {"type": "integer", "minimum": 1}
REPEATED_TEXT = {"type": "string", "repeatable": True}
TRUE_OR_FALSE = {"type": "string", "enum": ["1", "true", "yes", "on", "0", "false", "no", "off"]}
DRY_RUN_AND_JSON = {"dry-run": SWITCH, "json": SWITCH}

PAGE_GUARD_OPTIONS = {"dry-run": SWITCH, "run": SWITCH, "force-paths": POSITIVE_COUNT, "json": SWITCH}
ANALYSIS_PLAN_OPTIONS = {"profile": TEXT, "config": TEXT, "corpus-key": TEXT, "mode": TEXT, "category-set": TEXT, "category-key": TEXT, "full-corpus": SWITCH, "override": REPEATED_TEXT,
                         "run-id": TEXT, "biblicus-workdir": TEXT, "profiles": TEXT}
ASSIGNMENT_EXECUTION_OPTIONS = {
    "run-id": TEXT, "actor": TEXT, "assignee-key": TEXT, "config": TEXT, "biblicus-workdir": TEXT, "max-runtime-seconds": POSITIVE_COUNT,
    "sync-from-cloud": SWITCH, "skip-sync-from-cloud": SWITCH, "dry-run": SWITCH, "force": SWITCH, "include-analysis": SWITCH, "delete": SWITCH,
    "sync-s3": SWITCH, "sync-s3-apply": SWITCH, "stage": TEXT, "configuration": TEXT, "max-workers": TEXT, "corpus-key": TEXT, "types": TEXT,
    "use-llm": SWITCH, "only-missing": SWITCH, "persist-sidecars": TRUE_OR_FALSE, "llm-model": TEXT, "llm-reasoning-effort": TEXT, "progress-every": TEXT,
    "write-chunk-size": WHOLE_NUMBER, "max-count": WHOLE_NUMBER, "scan-limit": WHOLE_NUMBER, "model": TEXT, "summary-max-tokens": WHOLE_NUMBER,
}
CLASSIFIER_IDS = {"type": "string", "enum": ["reference-link-fit", "idea-pack-fit"]}
ITEM_VISIBILITY_OPTIONS = {"dry-run": SWITCH, "items": TRUE_OR_FALSE, "published-items": TRUE_OR_FALSE, "max-scan": COUNT, "json": SWITCH}
CORPUS_STATE_OPTIONS = {"corpus-key": TEXT, "config": TEXT, "force": SWITCH, "json": SWITCH}
CORPUS_SYNC_OPTIONS = {"corpus-key": TEXT, "config": TEXT, "force": SWITCH, "include-analysis": SWITCH, "delete": SWITCH, "dry-run": SWITCH, "json": SWITCH}
MESSAGE_SELECTION_OPTIONS = {"message-id": TEXT, "message-kind": TEXT, "max-scan": COUNT, "dry-run": SWITCH, "json": SWITCH}
BATCH_OPTIONS = {"corpus-key": TEXT, "batch-size": POSITIVE_COUNT, "start-batch": COUNT, "max-batches": COUNT, "run-dir": TEXT, "dry-run": SWITCH}


def _operator(sub: str, verb: str, function: str, summary: str, stage: str = "Operate", *, writes: bool, options: dict, required: tuple[str, ...] = (), positionals: tuple[Positional, ...] = (),
              local: str = "", local_with: str = "", cloud_with: tuple[str, ...] = ()) -> Verb:
    """``local`` is a sentence for the help text saying when the command runs on this machine alone (``local_with``, without any of ``cloud_with``)."""
    return wrapped("system", verb, f"system_cli:{function}", stage, summary, f"{summary} {OPERATOR}{(' ' + local) if local else ''}", "--help", sub_noun=sub,
                   lane=OPERATOR_WRITE, writes=writes, note="", local_with=local_with, cloud_with=cloud_with, options=options, positionals=positionals, required=required)


AUTH_IAM = "Writes to the site, so it runs on the command line only, with AWS credentials (papyrus --auth iam)."
SIGNED_IN = "Runs on the command line only, signed in with papyrus login or with AWS credentials (papyrus --auth iam)."


def _wrapped(sub: str, verb: str, function: str, summary: str, lane: str, stage: str, example: str = "", *, writes: bool, options: dict, required: tuple[str, ...] = (),
             positionals: tuple[Positional, ...] = (), before_site_checks: bool = False) -> Verb:
    """A command-line verb of ``system <sub> <verb>`` that checks its line against ``options`` and hands the words after it, unchanged, to the function it always ran."""
    iam = lane == OPERATOR_WRITE
    return wrapped("system", verb, function, stage, summary, f"{summary} {AUTH_IAM if iam else SIGNED_IN}", examples=(example or f"papyrus {'--auth iam ' if iam else ''}system {sub} {verb} --help",),
                   sub_noun=sub, lane=lane, writes=writes, note="", before_site_checks=before_site_checks, options=options, positionals=positionals, required=required)


# --- operator and session groups (PPY-6326a5): analysis, cyclotron, account and the Google secrets of a site repository ---
OPERATOR_AND_SESSION_VERBS: tuple[Verb, ...] = (
    _wrapped("analysis", "list-profiles", "analysis_profiles:analysis_profiles", "List the corpus analysis profiles.", CLI_ANY, "Inspect", example="papyrus system analysis list-profiles --json", writes=False, before_site_checks=True,
             options={"profiles": TEXT, "json": SWITCH}),
    _wrapped("analysis", "validate-profiles", "analysis_profiles:validate_analysis_profiles", "Check that the analysis profiles file is valid.", CLI_ANY, "Inspect", writes=False, before_site_checks=True,
             options={"profiles": TEXT}),
    _wrapped("analysis", "preview-reindex", "analysis_commands:analysis_reindex_plan", "Show what a reindex of a corpus would run, and write nothing.", CLI_ANY, "Inspect",
             example="papyrus system analysis preview-reindex --profile reference-entity-graph --corpus-key news", writes=False,
             options={**ANALYSIS_PLAN_OPTIONS, "output": TEXT}, required=("profile",)),
    _wrapped("analysis", "check-entity-graph-run", "analysis_commands:analysis_entity_graph_preflight", "Check that an entity graph run has everything it needs.", CLI_ANY, "Inspect", writes=False,
             options={**ANALYSIS_PLAN_OPTIONS, "json": SWITCH}),
    _wrapped("analysis", "list-graph-artifacts", "analysis_commands:analysis_graph_artifacts", "List the imported graph artifacts, newest first.", CLI_ANY, "Inspect", writes=False,
             options={"corpus-key": TEXT, "config": TEXT, "json": SWITCH}),
    _wrapped("analysis", "check-entity-graph", "analysis_commands:analysis_doctor_entity_graph", "Check the entity graph against the accepted References.", CLI_ANY, "Inspect", writes=False,
             options={"corpus-key": TEXT, "config": TEXT, "json": SWITCH}),
    _wrapped("analysis", "create-reindex-assignment", "analysis_commands:analysis_create_reindex_assignment", "Create the Assignment that runs a reindex.", OPERATOR_WRITE, "Operate", writes=True,
             options={**ANALYSIS_PLAN_OPTIONS, "section": TEXT, "actor": TEXT, "output": TEXT, "dry-run": SWITCH}, required=("profile",)),
    _wrapped("analysis", "run-profile", "analysis_commands:analysis_run_now", "Run one analysis profile now.", OPERATOR_WRITE, "Operate",
             example="papyrus --auth iam system analysis run-profile --profile reference-entity-graph", writes=True,
             options={**ANALYSIS_PLAN_OPTIONS, **ASSIGNMENT_EXECUTION_OPTIONS, "section": TEXT}, required=("profile",)),
    _wrapped("analysis", "run-assignment", "analysis_commands:analysis_execute_assignment", "Run an analysis Assignment.", OPERATOR_WRITE, "Operate", writes=True,
             options={**ASSIGNMENT_EXECUTION_OPTIONS, "assignment": TEXT}, required=("assignment",)),
    _wrapped("analysis", "publish-graph-snapshot", "analysis_commands:analysis_publish_graph_snapshot", "Publish an extraction snapshot as a graph artifact.", OPERATOR_WRITE, "Operate", writes=True,
             options={"corpus-key": TEXT, "snapshot": TEXT, "item-id": REPEATED_TEXT, "max-items": WHOLE_NUMBER, "config": TEXT, "biblicus-workdir": TEXT, "json": SWITCH, "dry-run": SWITCH},
             required=("corpus-key", "snapshot")),
    _wrapped("analysis", "import-graph-artifact", "analysis_commands:analysis_import_graph_artifact", "Import a graph artifact into the site's Concepts and relations.", OPERATOR_WRITE, "Operate", writes=True,
             options={"import-run": TEXT, "include-changes": SWITCH, "chunk-size": POSITIVE_COUNT, "max-parallel": POSITIVE_COUNT, "fast-apply": SWITCH, "resume": TRUE_OR_FALSE, "checkpoint": TEXT, "json": SWITCH,
                      "dry-run": SWITCH}, required=("import-run",)),
    _wrapped("cyclotron", "export-priming", "priming_export:cyclotron_export_priming", "Export a publication's editor labels as priming JSON Lines.", CLI_ANY, "Operate", writes=False,
             options={"publication": TEXT, "corpus-key": TEXT, "include-unlabeled": SWITCH, "out": TEXT}, required=("publication", "corpus-key")),
    _wrapped("cyclotron", "export-examples", "learning_classifiers_commands:cyclotron_export_examples", "Export the decisions people made as labeled examples for a classifier.", CLI_ANY, "Operate", writes=False,
             options={"classifier": CLASSIFIER_IDS, "corpus-id": TEXT, "split": {"type": "string", "enum": ["train", "held-out", "all"]}, "held-out-share": {"type": "number"}, "out": TEXT},
             required=("classifier", "corpus-id")),
    _wrapped("cyclotron", "evaluate-promotion", "learning_classifiers_commands:cyclotron_evaluate_promotion", "Check whether a trained classifier version may be promoted.", CLI_ANY, "Operate", writes=False,
             options={"classifier": CLASSIFIER_IDS, "corpus-id": TEXT, "predictions": TEXT, "store": TEXT, "held-out-share": {"type": "number"}},
             required=("classifier", "corpus-id", "predictions", "store")),
    _wrapped("account", "plan", "papyrus.account.cli:plan_command", "Read the live AWS account against its definition; report drift.", CLI_ANY, "Inspect", writes=False, before_site_checks=True,
             options={"definition": TEXT, "check": SWITCH}),
    _wrapped("account", "apply", "papyrus.account.cli:apply_command", "Plan the account; this version reports changes and applies none.", CLI_ANY, "Operate", writes=False, before_site_checks=True,
             options={"definition": TEXT, "check": SWITCH}),
    _wrapped("account", "write-stacks-file", "papyrus.account.cli:write_stacks_file_command", "Write infra/stacks.json, the deployer's config, from the definition.", CLI_ANY, "Operate", writes=False,
             before_site_checks=True, options={"definition": TEXT, "check": SWITCH}),
    _wrapped("site", "set-google-secrets", "papyrus.operator.site_google_secrets:set_google_secrets_command", "Store a site's Google sign-in client id and secret.", CLI_ANY, "Operate", writes=True, before_site_checks=True,
             options={"site": TEXT, "profile": TEXT, "account": TEXT, "region": TEXT, "app-id": TEXT, "branch": TEXT, "client-id": TEXT, "secret-stdin": SWITCH}),
    _wrapped("site", "check-google-secrets", "papyrus.operator.site_google_secrets:check_google_secrets_command", "Check a site's Google sign-in client id and secret.", CLI_ANY, "Inspect", writes=False, before_site_checks=True,
             options={"site": TEXT, "profile": TEXT, "account": TEXT, "region": TEXT, "app-id": TEXT, "branch": TEXT}),
    wrapped("system", "digest", "papyrus_content.authority_digest:digest_command", "Inspect", "List what ran on delegated authority since a time.",
            "Read only. Lists the pull requests merged into develop or main whose required checks (ts, python) were not green at the merge (an admin bypass), from the GitHub API; "
            "the local change sets this machine executed, from its run log (local-operator-runs.jsonl in the Papyrus state folder); edits to infra/pipeline/allowed-changes.json and whether "
            "the approvals file changed with them; and agent-policy changes, from the policy's version history. A source that cannot be read is named, never shown as empty. "
            "--since takes 24h, 2d, 1w or an ISO time. --repo OWNER/NAME names the GitHub repository (default: the checkout's). --no-local skips the run log and the policy history "
            "(what the daily workflow runs). Prints markdown, or --json.",
            examples=("papyrus system authority digest --since 24h", "papyrus system authority digest --since 2026-12-12T08:00:00Z --json"),
            sub_noun="authority", lane=OPERATOR_WRITE, writes=False, note="", before_site_checks=True,
            options={"since": TEXT, "repo": TEXT, "no-local": SWITCH, "json": SWITCH}, required=("since",)),
    wrapped("system", "verify", "papyrus.operator.release_verify:verify_command", "Inspect", "Run the post-release checks; print pass, fail or manual.",
            f"Run the checks of infra/pipeline/post-release-checks.yaml against the live sites and print pass, fail or manual with evidence for each; exits 1 when one fails. {OPERATOR} "
            "It reads only: it changes nothing. --site limits it to one site's checks, --since-version to the checks for changes released in that version or later.",
            examples=("papyrus --auth iam system release verify --site newsroom.machines-on-machines.anth.us",), sub_noun="release", lane=OPERATOR_WRITE, writes=False, note="",
            before_site_checks=True, options={"site": TEXT, "since-version": TEXT, "checks": TEXT, "json": SWITCH}),
    wrapped("system", "hold", "papyrus_content.newsroom_hold_commands:newsroom_hold_command", "Operate", "Hold a newsroom for a move, lift the hold, or say whether it is held.",
            "Put a newsroom on hold (hold on), lift it (hold off) or report it (hold status). While it is held every write to the backend's tables and buckets is refused with a plain message "
            "and reading and the public pages keep working; the console shows a banner. Works on any release, because the hold is a Deny statement set from outside the stack. "
            "Runs on the command line only, with AWS credentials for the site's account (--profile, --expect-account); --outputs stack:NAME names the backend's root stack. "
            "Hold on is refused while a scheduled publish exists.",
            examples=("papyrus system newsroom hold status --outputs stack:amplify-example-main-branch --expect-account ACCOUNT",), sub_noun="newsroom", lane=CLI_ANY, writes=True, note="",
            before_site_checks=True, positionals=(Positional("action", "action"),),
            options={"action": {"type": "string", "enum": ["on", "off", "status"]}, "outputs": TEXT, "profile": TEXT, "expect-account": TEXT, "region": TEXT, "json": SWITCH}, required=("action", "outputs")),
)
# --- end operator and session groups ---

VERBS: tuple[Verb, ...] = OPERATOR_AND_SESSION_VERBS + (
    Verb("system:deployments-show", "system", "show", "Inspect", "Show the recent build and deploy jobs.",
         f"Show the recent jobs of each configured build: the CMS, the reader and the staging build, each with status, kind, commit and times. --limit sets how many jobs to show per build (1 to 20, default 5). {ADMIN}",
         ("papyrus system deployments show", "papyrus system deployments show --limit 10"), sub_noun="deployments", lane=SYSTEM_READ),
    Verb("system:costs-show", "system", "show", "Inspect", "Show what the site's AI work has cost this day, week and month.",
         f"Show the AI spend of the site in the current budget cycles: dollars, calls, calls with no price on file (a total with any is partial) and whether runs are halted and why. --period shows one cycle; "
         f"--responsibility shows one agent's spend. {ADMIN}", ("papyrus system costs show", "papyrus system costs show --period week --responsibility rating"), sub_noun="costs", lane=SYSTEM_READ),
    Verb("system:costs-impact", "system", "impact", "Inspect", "Show which agents count as paid and whether a week fits the budget.",
         f"Show, from the last 14 days of runs, which automations count as paid, what a normal week of each costs as recorded and at the estimate set aside while a run is under way, "
         f"and the site's real budget with what is spent this period. Reads only. {ADMIN}", ("papyrus system costs impact",), sub_noun="costs", lane=SYSTEM_READ),
    Verb("system:corpora-show", "system", "show", "Inspect", "Show each corpus, its catalog file and whether it matches the records.",
         f"Show the site's corpora: role, item count, the catalog file in storage (exists, size, when it changed) and any issue (a catalog file that is missing, cannot be read, or lists a different number of items than the records). "
         f"--corpus-key shows one. {ADMIN}", ("papyrus system corpora show", "papyrus system corpora show --corpus-key mom"), sub_noun="corpora", lane=SYSTEM_READ),
    Verb("system:config-show", "system", "show", "Inspect", "Show the site's deployed configuration and settings.",
         f"Show what the site was deployed with (publication, tenant, versions, which MCP features are on), its editorial settings (checks on or off, languages) and its publish approval setting. {ADMIN}",
         ("papyrus system config show",), sub_noun="config", lane=SYSTEM_READ),
    _operator("pages", "rerender", "pages_rerender", "Rebuild pages from the deployed hooks, then purge what was written.", "Operate", writes=True,
              options={**PAGE_GUARD_OPTIONS, "story": TEXT, "indexes": SWITCH, "all": SWITCH, "under": REPEATED_TEXT, "no-invalidate": SWITCH, "status": SWITCH}),
    _operator("pages", "project", "pages_project", "Project the site's pages from the content store.", writes=True,
              options={"all": SWITCH, "listings": SWITCH, "item-pages": SWITCH, "reconcile": SWITCH, "item": TEXT, "unpublished": SWITCH, "unpublished-items": TEXT, "dry-run": SWITCH, "only": TEXT,
                       "amplify-outputs": TEXT, "from-dir": TEXT, "out": TEXT, "static-dir": TEXT, "knowledge-dir": TEXT, "allow-deletions": SWITCH, "bucket": TEXT, "json": SWITCH},
              local="With --from-dir DIR (and no --bucket) it projects a folder of content into --out DIR on this machine and needs no AWS credentials.",
              local_with="--from-dir", cloud_with=("--bucket",)),
    _operator("pages", "inspect", "pages_inspect", "Compare a page's record, its stored page and what the edge serves.", writes=False,
              options={**PAGE_GUARD_OPTIONS, "story": TEXT, "path": REPEATED_TEXT, "paths": TEXT, "fix": SWITCH}),
    _operator("pages", "update-live", "pages_update_live", "Re-project one Story, purge its pages and check the live page.", writes=True,
              options={**PAGE_GUARD_OPTIONS, "story": TEXT, "verify-seconds": WHOLE_NUMBER}, required=("story",)),
    _operator("pages", "create-renditions", "pages_create_renditions", "Create image renditions (sizes) for stored pictures.", writes=True,
              options={"backfill": SWITCH, "source": TEXT, "dry-run": SWITCH, "media-bucket": TEXT, "function-name": TEXT, "identity-pool-id": TEXT, "workers": WHOLE_NUMBER, "originals": SWITCH, "json": SWITCH}),
    _operator("deployments", "start-rebuild", "deployments_start_rebuild", "Start an Amplify rebuild of the reader or staging site.", writes=True,
              options={"reader": SWITCH, "staging": SWITCH, "app-id": TEXT, "branch": TEXT}),
    _operator("deployments", "upload-preview", "deployments_upload_preview", "Upload a built preview folder to the preview bucket.", writes=True,
              options={"dir": TEXT, "bucket": TEXT, "prefix": TEXT, "json": SWITCH}, required=("dir",)),
    _wrapped("config", "start-spime-history", "spime_settings:start_command", "Record when this site starts showing detailed story history.", OPERATOR_WRITE, "Operate", writes=True, options={}),
    _wrapped("config", "set-spime-mode", "spime_settings:set_mode_command", "Set site-wide story history to off, published or full.", OPERATOR_WRITE, "Operate", writes=True,
             options={"mode": {"type": "string", "enum": ["off", "published", "full"]}}, positionals=(Positional("mode", "mode"),), required=("mode",)),
    _operator("config", "set-publish-approval", "config_set_publish_approval", "Set publish approval and the note a live Story's change needs.", writes=True,
              options={"approval": {"type": "string", "enum": ["required", "not_required"]}, "live-change-note": {"type": "string", "enum": ["required", "optional"]},
                       "dry-run": SWITCH, "json": SWITCH}),
    _operator("config", "check-access", "config_check_access", "Check that the site's GraphQL API and the AWS identity can be reached.", writes=False, options={}),
    _operator("config", "check-schema", "config_check_schema", "Check that a GraphQL type has the named fields.", writes=False, options={"type": TEXT, "fields": TEXT, "field": TEXT}),
    _operator("content", "list-published", "content_list_published", "List the published articles.", writes=False, options={}),
    _operator("content", "seed-edition", "content_seed_edition", "Seed an edition's content.", writes=True,
              options={"seed": TEXT, "profile": TEXT, "upload-media": TRUE_OR_FALSE, "bucket": TEXT, "dry-run": SWITCH, "json": SWITCH}),
    _operator("content", "backfill-body-attachments", "content_backfill_body_attachments", "Backfill the body attachments of item versions.", writes=True, options=ITEM_VISIBILITY_OPTIONS),
    _operator("content", "scrub-inline-bodies", "content_scrub_inline_bodies", "Remove inline bodies that are stored as attachments.", writes=True, options=ITEM_VISIBILITY_OPTIONS),
    _operator("content", "derive-markus", "content_derive_markus", "Derive the Markus intermediate form of a Markdown file.", writes=False, options={"file": TEXT, "stdin": SWITCH, "emit-ir": SWITCH}),
    _operator("content", "import-markus", "content_import_markus", "Import Markus files as items.", writes=True,
              options={"content-dir": TEXT, "article-dirs": TEXT, "draft-dirs": TEXT, "aliases-file": TEXT, "image-source-dir": TEXT, "bucket": TEXT, "tenant": TEXT, "no-publish": SWITCH, "force": SWITCH,
                       "dry-run": SWITCH, "rebuild-app-id": TEXT, "rebuild-branch": TEXT, "no-trigger": SWITCH, "no-check": SWITCH, "json": SWITCH}, required=("content-dir",)),
    _operator("content", "export-published", "content_export_published", "Export the published items as Markus files.", writes=False,
              options={"out": TEXT, "tenant": TEXT, "drafts": SWITCH, "clean": SWITCH, "allow-empty": SWITCH, "bucket": TEXT, "auth": TEXT, "json": SWITCH}, required=("out",)),
    _operator("content", "copy-backend", "content_copy_backend", "Copy one backend's content to another.", writes=True,
              options={"source-outputs": TEXT, "target-outputs": TEXT, "source-profile": TEXT, "target-profile": TEXT, "expect-source-account": TEXT, "expect-target-account": TEXT, "s3-transfer": TEXT,
                       "s3-workers": POSITIVE_COUNT, "models": TEXT, "s3-prefixes": TEXT, "s3-keys": TEXT, "key-field-defaults": TEXT, "stamp-tenant": TEXT, "manifest-dir": TEXT, "apply": SWITCH,
                       "dry-run": SWITCH, "json": SWITCH}, required=("source-outputs", "target-outputs")),
    _operator("content", "convert-bodies", "content_convert_bodies", "Convert stored bodies to the current format.", writes=True, options={"models": TEXT, "dry-run": SWITCH, "apply": SWITCH, "json": SWITCH}),
    _operator("content", "adopt-tenant-data", "content_adopt_tenant_data", "Adopt rows written before tenants into a tenant.", writes=True, options={"tenant": TEXT, "models": TEXT, "rows-of-tenant-stories": SWITCH, "only-steps": SWITCH, "apply": SWITCH, "json": SWITCH}, required=("tenant",)),
    _operator("content", "backfill-tenant-id", "content_backfill_tenant_id", "Stamp the tenant id on rows written without one.", writes=True,
              options={"tenant": TEXT, "models": TEXT, "apply": SWITCH, "json": SWITCH}, required=("tenant",)),
    _operator("content", "clear-tenant-id", "content_clear_tenant_id", "Clear the tenant id of named rows on a site that has no tenant.", writes=True,
              options={"model": TEXT, "ids": TEXT, "apply": SWITCH, "json": SWITCH}, required=("ids",)),
    _operator("content", "convert-guideline-files", "content_convert_guideline_files", "Convert the writing guidelines to guideline files, once.", writes=True,
              options={"apply": SWITCH, "section": REPEATED_TEXT, "language": REPEATED_TEXT}),
    _operator("corpora", "check-local", "corpora_check_local", "Check a corpus's local folder and storage against the steering config.", writes=False, options=CORPUS_STATE_OPTIONS),
    _operator("corpora", "bootstrap-worker", "corpora_bootstrap_worker", "Print what a worker needs to start on a corpus.", writes=False, options=CORPUS_STATE_OPTIONS),
    _operator("corpora", "sync-from-cloud", "corpora_sync_from_cloud", "Copy a corpus from storage to this machine.", writes=True, options=CORPUS_SYNC_OPTIONS, required=("corpus-key",)),
    _operator("corpora", "sync-to-cloud", "corpora_sync_to_cloud", "Copy a corpus from this machine to storage.", writes=True, options=CORPUS_SYNC_OPTIONS, required=("corpus-key",)),
    _operator("site", "copy", "site_copy", "Copy a whole site.", writes=True,
              options={"from-api": TEXT, "corpus-key-map": TEXT, "to-api": TEXT, "from-media-bucket": TEXT, "to-media-bucket": TEXT, "models": TEXT, "media-prefixes": TEXT, "skip-media-prefix": REPEATED_TEXT,
                       "owner-map": TEXT, "keep-unmapped-owners": SWITCH, "region": TEXT, "from-profile": TEXT, "to-profile": TEXT, "apply": SWITCH, "dry-run": SWITCH, "verify": SWITCH, "json": SWITCH},
              required=("from-api", "corpus-key-map")),
    wrapped("system", "rebuild", "search_document.cli:command", "Operate", "Build the search document from the Stories and References that exist.",
         "Build the search document that stories list, stories search, references list and references search read. Run it once on a site after the deploy "
         "that adds the document, and again to repair it; the document is derived data, so a rebuild never loses anything. It previews by default and "
         "writes only with --write. --kind stories, references or all (the default) limits what is built; --corpus-key KEY[,KEY] limits the References to "
         "those corpora (the default is every corpus of the site); --no-text leaves out the captured text of References. On a shared stack each tenant has its own "
         "document: --tenant ID names the one to rebuild, and the rebuild refuses without a tenant. On a dedicated stack --tenant may name only the stack's own tenant. "
         "Needs AWS credentials.",
         examples=("papyrus system search-document rebuild", "papyrus system search-document rebuild --kind stories --write",
                   "papyrus system search-document rebuild --tenant alpha --write"),
            sub_noun="search-document", lane=OPERATOR_WRITE, writes=True, note="",
            options={"kind": {"type": "string", "enum": ["stories", "references", "all"]}, "corpus-key": TEXT, "no-text": SWITCH, "write": SWITCH, "dry-run": SWITCH, "tenant": TEXT}),
)

# --- remaining editorial groups (PPY-e509d3): maintenance that ran as the old sections, messages, home-page, batch and publication groups. Each checks its line against its flags and passes the words after it,
# unchanged, to the function it always ran, on either lane (signed in with papyrus login, or AWS credentials); backfill-feed-fields and backfill-operational-indexes need AWS credentials to write. ---
def _maintenance(sub: str, verb: str, function: str, summary: str, help_text: str, example: str = "", *, writes: bool, options: dict, required: tuple[str, ...] = ()) -> Verb:
    return wrapped("system", verb, function, "Operate", summary, help_text, example, sub_noun=sub, lane=CLI_ANY, writes=writes, note="", options=options, required=required)


_NEWSROOM = "newsroom_commands:"
_MESSAGES = "messages_commands:"
_DRY_RUN = "It writes unless --dry-run is given."
VERBS += (
    _maintenance("content", "recount-newsroom-summary", f"{_NEWSROOM}newsroom_recount_summary", "Recount the newsroom summary from the records.",
                 f"Recounts the newsroom summary record from the Corpora, Categories, Concepts, References and Messages the site holds. {_DRY_RUN}", "--dry-run", writes=True,
                 options={"dry-run": SWITCH, "json": SWITCH, "output": TEXT}),
    _maintenance("content", "backfill-feed-fields", f"{_NEWSROOM}newsroom_backfill_feed_fields", "Write the feed keys on records that predate them.",
                 f"Run once after the deploy that adds the feeds. {_DRY_RUN} A write needs AWS credentials (papyrus --auth iam); a dry run works signed in.", "--dry-run", writes=True, options=DRY_RUN_AND_JSON),
    _maintenance("content", "backfill-public-id-claims", "public_id_claims:backfill_public_id_claims", "Claim the public id of every Story, published or not.",
                 f"Writes the PublicIdClaim row of each Story's public id, computed or pinned: the published Stories, then every Story that was never published (a Story claims its id when it is created; this catches the ones made before). Run on each site after the deploy that adds the PublicIdClaim table, and again after the release that claims at creation; a clash (two Stories with one public id) is reported and never overwritten, and the command exits 1. {_DRY_RUN}", "--dry-run", writes=True,
                 options=DRY_RUN_AND_JSON),
    _maintenance("content", "list-claims-naming-a-translation", "public_id_claims:list_claims_naming_a_translation", "List public id claims that record a translation's lineage.",
                 "Lists the PublicIdClaim rows whose recorded lineage is not the original of their language group (public id, recorded lineage, original lineage). Reads the site's claims and writes nothing.",
                 "--json", writes=False, options={"json": SWITCH}),
    _maintenance("content", "migrate-board-stages", "board_stage_migration:migrate_board_stages", "Move Stories off the removed board stages (one time per site).",
                 "The board is now idea, reporting, review, published, held and spiked. Stories at assignment, copywriting, illustration or typesetting move to reporting, or to review when every development step "
                 "(research, outline, draft, copy edit, illustration) is closed. It lists, and does not rewrite, any story-state automation or site procedure step that names a removed stage. "
                 "Unlike the other maintenance commands it is a DRY RUN unless --apply is given: it prints the counts per stage and writes nothing. It delivers no story-state triggers. Run once on each site after the release that carries it.",
                 "--apply", writes=True, options={"apply": SWITCH, "json": SWITCH}),
    _maintenance("content", "migrate-reference-links", "reference_link_migration:migrate_reference_links", "Fold story-to-Reference see-also links into the Reference link.",
                 "A Reference is tied to a Story by one link with an optional role, and the Related findings rail shows every linked Reference except those in the Story's citations list. "
                 "This turns each old story-to-Reference see-also edge into that link with the role see_also (the note, who added it and when carry over; a pair that already has a link keeps its role) and retires the old edge, deleting nothing. "
                 "Cited and consulted links need no change. It is a DRY RUN unless --apply is given: it prints the counts (old edges, how many to link, Stories, evidence links by role) and writes nothing. "
                 "Run once on each site right after the release that carries it, then project the site again so every rail shows its links: papyrus system pages project --reconcile, dry run first.",
                 "--apply", writes=True, options={"apply": SWITCH, "json": SWITCH}),
    _maintenance("content", "record-pre-switch-addresses", "public_id_claims:record_pre_switch_addresses", "Record, once, the old address of each Story at the switch to ids.",
                 f"Run once on a site, after the release that has it and before the site switches its Story addresses to ids. Works out each published Story's slug-only page with the site's own projector (PAPYRUS_SITE_STATIC_DIR) and writes it on the Story's public id claim and published row, so the projector keeps serving the same page there, with a canonical link to the id address: a page, never a redirect. Refused when any claim already has them (the set is frozen and never grows) or a published Story has no claim (run backfill-public-id-claims first). {_DRY_RUN}", "--dry-run", writes=True,
                 options=DRY_RUN_AND_JSON),
    wrapped("system", "verify-addresses", "verify_addresses:verify_addresses_command", "Inspect", "Check that every Story is served at its id address.",
            "Reads the site's sitemap and, for every Story at an id address (/<base>/<id>/<slug>/), fetches that address, the bare id address and the id with "
            "another slug: each must answer 200 (a redirect fails), carry one papyrus-source-version marker and name the sitemap's address as canonical. "
            "Each frozen pre-switch slug-only address (from --pre-switch-file, the JSON record-pre-switch-addresses --json printed, or else read signed in from the published rows) must also answer 200 with the id page's marker and a canonical link to the id address; without either the check says it was skipped. Any other old address answers not found: Papyrus keeps no redirect. Reads only, so --site-url can be a local preview. Exits 1 when any check fails.",
            examples=("papyrus system pages verify-addresses --site-url https://example.com", "papyrus system pages verify-addresses --site-url http://localhost:5492 --json"),
            sub_noun="pages", lane=CLI_ANY, writes=False, note="", before_site_checks=True, options={"site-url": TEXT, "pre-switch-file": TEXT, "json": SWITCH}, required=("site-url",)),
    _maintenance("content", "backfill-operational-indexes", f"{_NEWSROOM}newsroom_backfill_operational_indexes", "Write the operational index keys on Assignments and import runs.",
                 f"Run once after the deploy that adds the indexes. {_DRY_RUN} A write needs AWS credentials (papyrus --auth iam); a dry run works signed in.", "--dry-run", writes=True, options=DRY_RUN_AND_JSON),
    _maintenance("content", "prune-attachments", f"{_NEWSROOM}newsroom_prune_attachments", "Remove stored payloads whose owner record is gone.",
                 f"--prefix defaults to newsroom/payloads/. {_DRY_RUN}", "--dry-run", writes=True, options={"bucket": TEXT, "prefix": TEXT, "dry-run": SWITCH, "json": SWITCH}),
    _maintenance("messages", "repair-status", f"{_NEWSROOM}newsroom_repair_message_status", "Give Messages that have no status the active status.",
                 f"--status defaults to active. {_DRY_RUN}", "--dry-run", writes=True, options={"status": TEXT, "max-scan": COUNT, "dry-run": SWITCH, "json": SWITCH}),
    _maintenance("messages", "export-legacy-comments", f"{_MESSAGES}messages_export_legacy_comments", "Export the legacy knowledge comments to a file.",
                 "It reads only.", "--output legacy-comments.json", writes=False, options={"output": TEXT}, required=("output",)),
    _maintenance("messages", "import-legacy-comments", f"{_MESSAGES}messages_import_legacy_comments", "Import legacy knowledge comments as Messages.",
                 _DRY_RUN, "--input legacy-comments.json --dry-run", writes=True, options={"input": TEXT, "dry-run": SWITCH}, required=("input",)),
    _maintenance("messages", "scrub-inline-content", f"{_MESSAGES}messages_scrub_inline_content", "Remove inline content from Messages whose body is stored.",
                 _DRY_RUN, "--dry-run", writes=True, options=MESSAGE_SELECTION_OPTIONS),
    _maintenance("messages", "backfill-bodies", f"{_MESSAGES}messages_backfill_message_body", "Store the body of Messages that keep it inline.",
                 _DRY_RUN, "--dry-run", writes=True, options=MESSAGE_SELECTION_OPTIONS),
    _maintenance("messages", "backfill-note-bodies", f"{_MESSAGES}messages_backfill_note_message_body", "Store the body of note Messages that keep it inline.",
                 _DRY_RUN, "--dry-run", writes=True,
                 options={"message-id": TEXT, "assignment-id": TEXT, "tavily-only": TRUE_OR_FALSE, "max-scan": COUNT, "dry-run": SWITCH, "json": SWITCH}),
    _maintenance("messages", "convert-insights-to-notes", f"{_MESSAGES}messages_migrate_insights_to_notes", "Convert legacy insight Messages and relations to notes.",
                 _DRY_RUN, "--dry-run", writes=True, options=DRY_RUN_AND_JSON),
    _maintenance("pages", "write-home-page-snapshot", "home_page.commands:home_page_snapshot", "Write the home page's data file of accepted and recommended References.",
                 "Writes the file only when it changed and then re-renders the pages that read it; --dry-run prints the counts, the size and the exact keys it would write. "
                 "A write needs --static-dir with the site's projection.json, and --out DIR or --site-bucket B.",
                 "--static-dir web/static --dry-run", writes=True,
                 options={"site": TEXT, "site-bucket": TEXT, "out": TEXT, "static-dir": TEXT, "auth": {"type": "string", "enum": ["user", "iam"]}, "amplify-outputs": TEXT, "dry-run": SWITCH, "json": SWITCH}),
    _maintenance("corpora", "register-catalog-in-batches", "batch_commands:register_catalog_batches", "Register a catalog's References in batches.",
                 _DRY_RUN, "--corpus-key mom --dry-run", writes=True,
                 options={**BATCH_OPTIONS, "config": TEXT, "catalog": TEXT, "ingestion-rationale": TEXT}, required=("corpus-key",)),
    _maintenance("corpora", "enrich-references-in-batches", "batch_commands:run_post_ingestion_enrichment_batches", "Run the post-ingestion enrichment over a corpus in batches.",
                 _DRY_RUN, "--corpus-key mom --dry-run", writes=True,
                 options={**BATCH_OPTIONS, "scan-limit": POSITIVE_COUNT, "summary-max-tokens": POSITIVE_COUNT, "model": TEXT, "recent-only": SWITCH}, required=("corpus-key",)),
    _maintenance("site", "create-publication", "publication:publication_init_command", "Create a publication's corpus if the site has none.",
                 "Creates the publication's canonical corpus, or says it exists.", "--key my-publication --name \"My Publication\"", writes=True, options={"key": TEXT, "name": TEXT}, required=("key", "name")),
)
# --- end remaining editorial groups ---

# --- end operator and session groups ---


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
    if result.get("note"):
        lines.append(result["note"])
    return lines


TEXT_RENDERERS = {"system deployments show": _deployments, "system costs show": _costs}
