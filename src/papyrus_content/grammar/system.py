"""The ``papyrus system`` commands (PPY-7f1d9e, PPY-388a28): deployments, costs, corpora, site settings and the search document.

Four reads, for the site's admin group over the hosted tools. Every other command is an operator command that runs only on the command line with AWS
credentials (``papyrus --auth iam system ...``) and hands its flags to the command it replaced (``system_cli.py``); ``--help`` on each prints that command's flags.
"""
from . import tolerant
from ..command_registry import OPERATOR_WRITE, SYSTEM_READ, Former, Group, Verb

GROUP = Group("system", "System & Navigation", "Deployments, costs and site settings.", ("Inspect", "Operate"), {
    "deployments": "Builds and deploys of the CMS, reader and staging sites.",
    "costs": "What the site's AI work costs.",
    "corpora": "The site's corpora and their catalogs.",
    "config": "The site's deployed configuration and settings.",
    "pages": "Rendering, projecting and checking the site's pages.",
    "content": "Content maintenance: imports, exports, conversions and backfills.",
    "site": "Copying a whole site.",
    "search-document": "The derived document that stories and references list and search read.",
}, cli_migrated=True)

ADMIN = "For the site's admin group over the hosted tools; on the command line it runs with whatever credentials you have."
OPERATOR = "Operator command: runs on the command line only, with AWS credentials (papyrus --auth iam). Add --help for its flags."


def _operator(sub: str, verb: str, function: str, summary: str, stage: str = "Operate") -> Verb:
    words = f"system {sub} {verb}"
    return Verb("", "system", verb, stage, summary, f"{summary} {OPERATOR}", (f"papyrus {words} --help",), sub_noun=sub, lane=OPERATOR_WRITE,
                cli_function=f"system_cli:{function}")


VERBS: tuple[Verb, ...] = (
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
    _operator("pages", "rerender", "pages_rerender", "Rebuild pages from the deployed hooks, then purge what was written.", "Operate"),
    _operator("pages", "project", "pages_project", "Project the site's pages from the content store."),
    _operator("pages", "inspect", "pages_inspect", "Compare a page's record, its stored page and what the edge serves."),
    _operator("pages", "update-live", "pages_update_live", "Re-project one Story, purge its pages and check the live page."),
    _operator("pages", "create-renditions", "pages_create_renditions", "Create image renditions (sizes) for stored pictures."),
    _operator("deployments", "start-rebuild", "deployments_start_rebuild", "Start an Amplify rebuild of the reader or staging site."),
    _operator("deployments", "upload-preview", "deployments_upload_preview", "Upload a built preview folder to the preview bucket."),
    _operator("config", "set-publish-approval", "config_set_publish_approval", "Set whether publishing needs a person's approval."),
    _operator("config", "check-access", "config_check_access", "Check that the site's GraphQL API and the AWS identity can be reached."),
    _operator("config", "check-schema", "config_check_schema", "Check that a GraphQL type has the named fields."),
    _operator("content", "list-published", "content_list_published", "List the published articles."),
    _operator("content", "seed-edition", "content_seed_edition", "Seed an edition's content."),
    _operator("content", "backfill-body-attachments", "content_backfill_body_attachments", "Backfill the body attachments of item versions."),
    _operator("content", "scrub-inline-bodies", "content_scrub_inline_bodies", "Remove inline bodies that are stored as attachments."),
    _operator("content", "derive-markus", "content_derive_markus", "Derive the Markus intermediate form of a Markdown file."),
    _operator("content", "import-markus", "content_import_markus", "Import Markus files as items."),
    _operator("content", "export-published", "content_export_published", "Export the published items as Markus files."),
    _operator("content", "copy-backend", "content_copy_backend", "Copy one backend's content to another."),
    _operator("content", "convert-bodies", "content_convert_bodies", "Convert stored bodies to the current format."),
    _operator("content", "adopt-tenant-data", "content_adopt_tenant_data", "Adopt rows written before tenants into a tenant."),
    _operator("content", "backfill-tenant-id", "content_backfill_tenant_id", "Stamp the tenant id on rows written without one."),
    _operator("content", "convert-guideline-files", "content_convert_guideline_files", "Convert the writing guidelines to guideline files, once."),
    _operator("corpora", "check-local", "corpora_check_local", "Check a corpus's local folder and storage against the steering config."),
    _operator("corpora", "bootstrap-worker", "corpora_bootstrap_worker", "Print what a worker needs to start on a corpus."),
    _operator("corpora", "sync-from-cloud", "corpora_sync_from_cloud", "Copy a corpus from storage to this machine."),
    _operator("corpora", "sync-to-cloud", "corpora_sync_to_cloud", "Copy a corpus from this machine to storage."),
    _operator("site", "copy", "site_copy", "Copy a whole site."),
    Verb("", "system", "rebuild", "Operate", "Build the search document from the Stories and References that exist.",
         "Build the search document that stories list, stories search, references list and references search read. Run it once on a site after the deploy "
         "that adds the document, and again to repair it; the document is derived data, so a rebuild never loses anything. It previews by default and "
         "writes only with --write. --kind stories, references or all (the default) limits what is built; --corpus-key KEY[,KEY] limits the References to "
         "those corpora (the default is every corpus of the site); --no-text leaves out the captured text of References. Needs AWS credentials.",
         ("papyrus system search-document rebuild", "papyrus system search-document rebuild --kind stories --write"),
         sub_noun="search-document", lane=OPERATOR_WRITE, cli_function="search_document.cli:command"),
)

FORMER: tuple[Former, ...] = (
    Former("ops", (), "is gone. Its commands moved to papyrus system, papyrus knowledge and papyrus messages; run papyrus system --help."),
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
    Former("ops categories", ("knowledge topics",)), Former("ops relations", ("knowledge concepts import-types", "knowledge concepts backfill", "knowledge concepts labels", "knowledge concepts migrate-concept-tags")), Former("ops messages", ("messages",)),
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
