"""One table of every `papyrus` command's usage: what `--help`, a bare invocation and `papyrus <group>` print.

Each entry is keyed by the words that name the command (`"stories create"`, `"system pages rerender"`) and holds a one-line
summary, the usage (flags), the lane and what the command does to the site:

* lane: `editor` (works signed in with `papyrus login`), `operator` (needs AWS credentials, named with `papyrus --auth iam`),
  `both`, or `unverified` (an entry drafted from the code that nobody has run on the editor lane yet: treat it as operator-only).
* writes: `reads` (never writes), `local` (writes only a local file), `dry-run` (writes unless `--dry-run`), `writes` (writes immediately, no `--dry-run`),
  `unknown` (drafted from the code: assume it writes immediately when the usage shows no `--dry-run`).

Hand-written entries here win over the drafted ones in `command_usage_generated.py`. A command with no entry at all still prints a
usage block that says so. `procedures/newsroom/tests/test_agent_cli_guide.py` fails when a route has no usage, and it checks every
`--flag` that `src/papyrus_content/data/agent-cli-guide.md` uses against the usage text printed here, so change an entry when you change a command.
"""
from __future__ import annotations

from dataclasses import dataclass

from .command_usage_generated import GENERATED


@dataclass(frozen=True)
class Usage:
  path: str
  summary: str
  usage: str
  lane: str
  writes: str
  guide: str = ""

  def render(self) -> str:
    lines = [f"Usage: papyrus {self.path} {self.usage}".rstrip()]
    if self.summary:
      lines.append(f"  {self.summary}")
    lines.append(f"  Lane: {LANE_TEXT[self.lane]}")
    lines.append(f"  Writes: {WRITES_TEXT[self.writes]}")
    if self.guide:
      lines.append(f"  Recipe: papyrus guide {self.guide}")
    return "\n".join(lines)

  def one_line(self) -> str:
    return self.summary or f"({self.path})"


LANE_TEXT = {
  "editor": "editor (signed in with `papyrus login`, the default lane); the operator lane (AWS credentials) is not needed.",
  "operator": "operator (AWS credentials, named with `papyrus --auth iam ...` or PAPYRUS_GRAPHQL_AUTH=iam). A signed-in editor session is refused.",
  "both": "both (signed-in editor with `papyrus login`, the default, or operator with AWS credentials named with `papyrus --auth iam`).",
  "files": "none: it works on a folder of files on this machine, with no sign-in and no site.",
  "account": "none of the site lanes: no Papyrus site and no `papyrus login`. It reads an AWS account with the AWS CLI profile the definition names (an SSO sign-in a person made).",
  "unverified": "not verified on the signed-in editor lane; treat it as operator-only (`papyrus --auth iam` with AWS credentials).",
}
WRITES_TEXT = {
  "reads": "nothing; read only.",
  "dry-run": "yes, by default. Pass --dry-run to preview without writing.",
  "local": "nothing on a site; it writes only the local file named in its usage.",
  "writes": "yes, immediately. This command has NO --dry-run: do not run it to see what it does.",
  "apply": "only with --apply; without it, a dry run that writes nothing.",
  "write-flag": "only with --write; without it, a preview that writes nothing.",
  "unknown": "not stated for this command. If the usage shows no --dry-run, assume it writes immediately.",
}

_DRY = "dry-run"


def _e(path: str, summary: str, usage: str, lane: str, writes: str, guide: str = "") -> tuple[str, Usage]:
  return path, Usage(path, summary, usage, lane, writes, guide)


_ENTRIES = dict([
  # ---- references: find -------------------------------------------------------------------------------------------
  _e("references add-to-local-pod", "Register a Reference in the local pod only (a developer's Kanbus pod; it does not touch a site).",
     "[--url URL] [--title TEXT] [--status pending] [--why TEXT] [--story ID] [--corpus-key KEY] [--id ID] [--backend local|cloud]", "both", "writes", ""),
  # ---- references: file from URLs ---------------------------------------------------------------------------------
  _e("references make-catalog", "Turn a text file of URLs into a catalog.json (local file only; nothing is sent to a site).",
     "--input SOURCES_FILE --output CATALOG.json", "both", "local", "curate-references"),
  _e("references prepare-catalog", "Add steering-config defaults to a catalog. Needs a local steering config: do not use it signed in.",
     "--catalog CATALOG.json --output PREPARED.json --corpus-key KEY [--config STEERING.yml]", "operator", "local", "curate-references"),
  _e("references create-from-catalog", "File the catalog's sources as pending References. Safe to re-run: the id comes from the URL.",
     "--catalog CATALOG.json [--corpus-key PUBLICATION_KEY] [--status pending] [--ingestion-rationale TEXT] [--config STEERING.yml] [--dry-run]  "
     "(signed in, every item holds only source_uri, item_id, title, media_type, ingestion_rationale; set PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300)", "both", _DRY, "curate-references"),
  _e("references create-from-catalog-split", "Operator: split a catalog into research and news corpora, then register each.",
     "--catalog CATALOG.json [--config STEERING.yml] [--research-corpus-key KEY] [--news-corpus-key KEY] [--dry-run]", "operator", _DRY, ""),
  # ---- references: the signed-in workers that read a connection the platforms answer (legacy-routes slice) ---------
  _e("references capture-transcripts", "Read the transcripts of videos that have no captured content and save them, as the signed-in editor (no AWS credentials). Run it on a non-cloud connection: YouTube refuses cloud addresses.",
     "[--site SITE] [--corpus-key KEY[,KEY...]] [--status pending|accepted|rejected|all[,...]] [--limit N] [--pace SECONDS] [--dry-run]", "editor", _DRY),
  _e("references repair-titles", "Give References whose title is a web address the page's real title, as the signed-in editor (no AWS credentials). Previews by default.",
     "[--site SITE] [--corpus-key KEY[,KEY...]] [--status pending|accepted|rejected|all[,...]] [--limit N] [--pace SECONDS] [--fetch] [--write]  (--write records titles already stored with the Reference; --fetch, with --write, reads the pages of the rest)",
     "editor", "write-flag"),
  _e("references capture-thumbnails", "Give each video Reference its own thumbnail, copied into the site's media storage and recorded on the Reference, as the signed-in editor (no AWS credentials). Previews by default; run it on a connection the video platforms answer.",
     "[--site SITE] [--corpus-key KEY[,KEY...]] [--status pending|accepted|rejected|all[,...]] [--limit N] [--pace SECONDS] [--bucket BUCKET] [--identity-pool-id ID] [--write]", "editor", "write-flag"),
  _e("references audit-relevance", "Audit the Cyclotron's relevance predictions against the decisions people made. Reads every Reference.", "[--json]", "both", "reads"),
  # ---- guidelines: the editorial policies (the old `editorial` commands) -------------------------------------------
  _e("guidelines show-policy-pack", "Print the site's effective policy pack for a desk.", "[--section KEY] [--language TAG] [--output FILE]", "both", "reads"),
  _e("guidelines import-style-profile", "Add a style profile's controls to the site as editorial policies.", "--profile STYLE-PROFILE.yml [--replace]", "both", "writes"),
  _e("guidelines list-policies", "List the site's editorial policies: scope, language, key, severity, enabled, source.", "[--json]", "both", "reads"),
  _e("guidelines import-starter-policies", "Add a starter pack's policies that the site does not have yet.", "NAME  (ai-writing-tells, plain-language, asd-ste100, typography-es ...)", "both", "writes"),
  _e("guidelines ensure-default-policies", "Write the language of older policies, then import the starter packs of every enabled language once (what a deploy does).", "", "both", "writes"),
  _e("guidelines add-policies", "Create or version policies from a policy-pack-v1 file.", "--file PACK [--dry-run] [--publication KEY] [--actor NAME]", "both", _DRY),
  _e("guidelines export-policies", "Write the site's publication policies as a policy-pack-v1 file.", "--file PACK [--language TAG] [--pack-id ID] [--pack-version V] [--publication KEY]", "both", "reads"),
  _e("guidelines apply-copy-edits", "Apply a policy's mechanical fixes to a Story version as a new version, attach rewrite options for the rest, and raise a review.",
     "--story LINEAGE [--version ID] [--no-suggest] [--dry-run] [--json]", "both", _DRY),
  # ---- references: tag and link -----------------------------------------------------------------------------------
  _e("references create-concept", "Make a concept and tag a Reference with it (the only way an editor makes a concept).",
     "REF --concept NAME [--display-name TEXT] [--note TEXT] [--dry-run]  (a concept is tagged with tagged_with; to tag with a concept that exists use `references link-concept`, "
     "to link two References use `references link-reference`)", "editor", _DRY, "curate-references"),
  _e("references list-link-problems", "List Reference concept tags that are not the official shape (legacy related_to, no public page).",
     "(--reference ID|LINEAGE | --corpus-id ID) [--json]", "both", "reads", "checks"),
  _e("references assign-sections-automatically", "Give each accepted Reference with no section (and no person's clear) the section the site cyclotron is sure of, by the threshold learned from the approved Section proof.",
     "[--config STEERING.yml] [--doctrine DOCTRINE.yml] [--all] [--worker NAME] [--dry-run] [--json]  (--doctrine is required unless --dry-run)", "both", _DRY, ""),
  _e("references promote-to-article", "Promote a Reference into a section.", "REFERENCE --section SECTION [--actor-label NAME] [--dry-run]", "operator", _DRY, ""),
  _e("references suggest-links", "Suggest related References and concepts from the vector index, written as `suggested` links.",
     "--corpus-id ID --reference-id ID [--dry-run]  (needs PAPYRUS_S3_VECTOR_INDEX_ARN: fails signed in; editors use `stories suggest-links` and `knowledge concepts related`)",
     "operator", _DRY, "find"),
  _e("references accept-automatically", "Run the router's automatic acceptance against one site.", "--site KEY [--corpus-key KEY] [--positive-label LABEL] [--precision P] [--latency-quantile Q] [--dry-run]", "operator", _DRY, ""),
  _e("references accept-linked", "Accept every pending Reference that is already linked to a Story, a concept or another Reference (the rule new links follow on their own).",
     "--corpus-key KEY[,KEY...] [--agent YOUR_NAME] [--dry-run] [--json]", "both", _DRY, ""),
  _e("references queue-predictions", "Queue a Cyclotron prediction for every pending Reference that has none.", "(--site KEY | --corpus-key KEY[,KEY...]) [--dry-run]", "operator", _DRY, ""),
  _e("references list-predictions", "List Cyclotron predictions for a corpus's References.", "--corpus-key KEY [--status STATUS] [--limit N] [--category-set ID] [--config STEERING.yml]", "operator", "reads", ""),
  # ---- stories ----------------------------------------------------------------------------------------------------
  _e("stories export-files", "Write a Story's stored body and front matter to two files, exactly what `stories save-revision` takes back. Read only.",
     "--story LINEAGE --body-file FILE --front-matter-file FILE [--version N] [--json]", "both", "reads", "write-story"),
  _e("stories localize-all", "Find every published Story with no up-to-date translation in a language (or in every enabled language) and translate them all (operator lane or an automation). One Story is asked for with `stories localize`.",
     "(--language TAG | --all-languages) [--publish-clean] [--dry-run] [--concurrency N] [--ceiling-usd N] [--updated-since DATE|7d|1w] [--updated-before DATE|7d|1w] [--procedure KEY] [--automation ID] [--openai-key-parameter SSM_PARAMETER] [--json]  (one row per Story and language: saved, failed, up to date, cost)",
     "operator", _DRY, ""),
  _e("stories list-scheduled", "List the scheduled, overdue and blocked versions soonest first, of one Story or of the site between two times.",
     "[--story LINEAGE] [--from TIME] [--to TIME] [--state scheduled|publishing|blocked|overdue ...] [--json]", "editor", "reads", "publish"),
  _e("stories suggest-publish-time", "Read only. The next time to schedule a Story, learned from the publication's own first-publication history (or why there is none yet).",
     "[--story LINEAGE] [--json]  (--story leaves that Story's own schedule out of the latest scheduled time)", "editor", "reads", "publish"),
  _e("stories suggest-links", "Rank related articles, posts and References for a Story, with the command that links each.",
     "STORY_ID [--kinds articles,posts,references] [--limit N] [--min-score S] [--include-linked] [--json]", "both", "reads", "find"),
  _e("stories suggest-associations", "Suggest related content for a Story or a Reference: concepts named in its own text, then related articles, posts and References. Read only.",
     "(--story LINEAGE|SLUG | --reference ID) [--kinds articles,posts,references] [--limit N] [--json]  (no embedding key needed; each hit comes with its link command)", "both", "reads", "find"),
  _e("stories list-link-problems", "List Story links and concept tags that are not the official shape. Read only; fixing is out of scope.",
     "[--story LINEAGE|SLUG] [--json]", "both", "reads", "checks"),
  _e("stories check-lenses", "Check a Story's audience lenses (people, agents, search, social); fix the findings before closing a lens step.",
     "--story LINEAGE [--lens people|agents|search|social] [--static WEB_DIRECTORY] [--json]  (--static defaults to PAPYRUS_SITE_STATIC_DIR)", "both", "reads", "checks"),
  _e("stories check-facts", "The Fact-check step: print the worklist of a Story's cited sources and passages, or check and record the filled-in answers (each source exists, a quoted line supports each passage, the most primary source).",
     "--story LINEAGE [--version N] [--worklist-file FILE] [--json]  |  --story LINEAGE [--version N] --record ANSWERS.yaml [--agent YOUR_NAME] [--dry-run] [--json]  "
     "(a source that refuses programs: save its text and give it as sourceTextFile; only a check with no finding is recorded and closes the step)", "both", _DRY, "checks"),
  _e("stories measure-text", "Plain measurements of a Story's text from Humanus: size, structure, sourcing and the change from another version. Guidance, never a limit. Read only.",
     "[--story LINEAGE] [--body-file FILE] [--front-matter-file FILE] [--language TAG] [--json]  (--story alone: the current version against the one before it; --body-file: a draft before it is saved, against the story's current version when --story is given; a draft with no --story needs --language)", "both", "reads", "checks"),
  _e("stories add-note", "Add a note to a Story: an agent's note (shown labelled as AI) when --agent names the agent, otherwise a person's note.",
     "STORY_ID (--body TEXT | --body-file FILE) [--agent NAME] [--summary TEXT] [--kind note|research_packet|reporting_context_packet|draft_note|editor_note] [--reference LINEAGE] [--version N] [--author-label NAME] [--dry-run]  "
     "(--kind is for a person's note only; --author-label is for the operator lane, where nobody is signed in)", "both", _DRY, ""),
  _e("stories assign-research", "Open a research assignment for an idea Story.",
     "--story LINEAGE (--direction TEXT | --direction-file FILE) [--type research.multi] [--title TEXT] [--actor-label NAME] [--dry-run]", "operator", _DRY, ""),
  _e("stories write-draft", "Draft a Story's body with the writing model.", "--story LINEAGE [--direction TEXT] [--dry-run]", "operator", _DRY, ""),
  _e("stories write-outline", "Outline a Story with the writing model.", "--story LINEAGE [--direction TEXT] [--dry-run]", "operator", _DRY, ""),
  _e("stories fire-triggers", "Deliver the stage-entry triggers for the Story's current stage and version.", "--story LINEAGE", "operator", "writes", ""),
  _e("stories backfill-checklists", "Add the procedure checklist to Stories that lack one.", "[--dry-run] [--stage STAGE ...] [--page-size N]", "operator", _DRY, ""),
  _e("stories repair-versions", "Repair a Story's version records.", "--story LINEAGE [--dry-run]", "operator", _DRY, ""),
  _e("stories backfill-head-index", "Fill in and check the head stage key (one row per Story in the head stage index). A dry run unless --apply.",
     "[--apply] [--dry-run] [--stage STAGE ...] [--rate N]  (a dry run unless --apply; --rate is writes a second, default 5)", "both", "apply", ""),
  _e("stories import-edition", "Save independently authored copy as an unpublished companion in a language family, with its own sources and editorial checklist. Never translates or publishes; refuses existing editions and in-flight translation work.",
     "--story LINEAGE --language TAG --body-file FILE --front-matter-file FILE --written-by NAME --author-kind agent|person --reason TEXT [--dry-run] [--json]", "both", _DRY, ""),
  _e("stories import-translation", "Attach finished copy, written by a person or another agent, as the translation of a published Story: an unpublished version whose every block is pinned to the writer (a later translation run keeps it), checked with the parity, glossary and language rules and no model. A copy that does not line up block for block, or changes a link, credit or figure, is refused; an error finding leaves its checked-against-the-original step open. Never publishes.",
     "--story LINEAGE --language TAG --body-file FILE [--front-matter-file FILE] --written-by NAME [--drafting-by-ai] --reason TEXT [--dry-run] [--json]  (FILE is Markdown with the English's blocks in order; the front matter is YAML with title, dek, and blurb and imageAlt when the English has them)", "both", _DRY, ""),
  _e("stories correct-translation", "Save a correction of a translation as a new version whose edited blocks are pinned to the person (a later translation run keeps them while the English is unchanged); with --author-kind agent they stay the machine's. The approver is metadata only, never on the page. A draft unless --publish.",
     "--story LINEAGE --language TAG --edits-file FILE --edited-by PERSON --reason TEXT [--author-kind person|agent] [--approved-by PERSON] [--publish [--verify]] [--dry-run] [--json]  (FILE is [{\"from\": \"old wording\", \"to\": \"new wording\", \"every\": false}]; the old wording must occur once unless every is true)", "both", _DRY, ""),
  _e("stories backfill-languages", "Write the language and the language group on every Item row written before those fields existed (the site's primary language).",
     "[--dry-run] [--rate N]  (--rate is writes a second, default 5)", "both", _DRY, ""),
  _e("stories backfill-decks", "Bring every Item's and published row's deck column to the dek its front matter holds. Writes only the derived column.",
     "[--dry-run] [--rate N]  (--rate is writes a second, default 5)", "both", _DRY, ""),
  _e("stories backfill-published-dates", "Give published Stories their first publication time and the served version's publish time, from what their versions recorded. A dry run unless --apply.",
     "[--apply] [--dry-run] [--rate N]  (a dry run unless --apply; --rate is writes a second, default 5)", "both", "apply", ""),
  _e("stories repair-image-paths", "Repair image paths in a Story's versions. Read only unless you pass --write.", "--story LINEAGE [--write] [--bucket B] [--identity-pool-id ID]", "operator", "reads", ""),
  # ---- knowledge --------------------------------------------------------------------------------------------------
  _e("knowledge concepts import-relation-types", "Operator: import the relation-type vocabulary. Writes immediately.", "[--config FILE]", "operator", "writes", ""),
  _e("knowledge concepts backfill-relations", "Operator: backfill concept relations.", "[--config FILE] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge concepts link", "Link two concepts with a related_to link and the words that say how they relate.",
     "--key CONCEPT --to CONCEPT --note TEXT [--dry-run]  (CONCEPT is a node key, node id or lineage id; running it again replaces the words)", "editor", _DRY, "curate-references"),
  _e("knowledge concepts rename", "Rename a concept.", "--key KEY --name NEW_NAME --actor ai|human [--actor-name N] [--dry-run]", "both", _DRY, ""),
  _e("knowledge concepts edit-aliases", "Add an alias to a concept, or take one off.", "--key KEY (--add NAME | --remove NAME) --actor ai|human [--actor-name N] [--dry-run]", "both", _DRY, ""),
  _e("knowledge concepts describe", "Set a concept's description.", "--key KEY --text DESCRIPTION --actor ai|human [--actor-name N] [--dry-run]", "both", _DRY, ""),
  _e("knowledge concepts accept-description", "A person accepts the description a concept already has.", "--key KEY --actor human [--actor-name N] [--dry-run]", "both", _DRY, ""),
  _e("knowledge concepts set-page", "Decide whether a concept has a public page.", "--key KEY --set yes|no|machine --actor ai|human [--actor-name N] [--dry-run]", "both", _DRY, ""),
  _e("knowledge concepts change-kind", "Change a concept's kind.", "--key KEY --kind KIND --actor ai|human [--actor-name N] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge concepts create", "Create an accepted concept (or find it), add its aliases, and tag Disambiguation when a name is ambiguous across kinds. Refuses a duplicate of an accepted concept.",
     "--kind KIND --name NAME [--alias A ...] --actor ai|human [--actor-name N] [--corpus-key K | --corpus-id ID] [--dry-run]  (repeat --alias for each other name)", "operator", _DRY, "curate-references"),
  _e("knowledge concepts list-duplicates", "List the pairs of accepted concepts in which one duplicates the other, with the rule and the merge command. Read only.",
     "[--kind KIND] [--json]", "operator", "reads", "curate-references"),
  _e("knowledge concepts write-registry", "Write the entity registry JSON for `knowledge extract-entities --registry`.", "--out FILE [--vocabulary FILE]", "operator", "reads", ""),
  _e("knowledge corpus query", "Query the shared knowledge engine: ranked records around a query text or anchors. Prints one JSON object; with no query it still succeeds, with an empty one.",
     "(--query TEXT | --anchor KIND:ID [--anchor ...] | --input FILE|-) [--profile researcher|reporter|reporting|editor|reviewer|chat] [--format structured|markdown|both] "
     "[--site HOST] [--max-tokens N] [--depth N] [--top-k N] [--include-kind KIND ...] [--exclude-kind KIND ...] [--execution auto|remote|local]",
     "both", "reads", "find"),
  # ---- ops content ------------------------------------------------------------------------------------------------
  _e("system pages update-live", "Re-project one Story, purge exactly its pages and the index pages that list it, check the live page.",
     "--story LINEAGE [--run] [--force-paths N] [--verify-seconds N] [--dry-run] [--json]  (without --run a wide purge stays a dry run)", "operator", _DRY, "publish"),
  _e("system pages rerender", "Rebuild pages from the deployed hooks, then purge what was written (--no-invalidate: do not purge).",
     "(--story LINEAGE | --indexes | --all) [--no-invalidate] [--status] [--dry-run] [--json]  (the job is followed to the end: exit 0 done, 1 failed, 5 still running or outcome not known, neither a failure; --status asks once where the job stands)", "operator", _DRY, "publish"),
  _e("system pages inspect", "Read only unless --fix: the record, the stored page and what the edge serves, with one verdict.",
     "(--path PATH | --story LINEAGE) [--fix] [--run] [--force-paths N] [--json]", "operator", "reads", "publish"),
  _e("system config check-access", "Check GraphQL reachability and the AWS identity (operator lane).", "", "operator", "reads", ""),
  _e("system content list-published", "List published articles.", "articles", "operator", "reads", ""),
  _e("system config start-spime-history", "Record when this site starts showing detailed story history. Repeating the command returns the original instant.", "", "operator", "writes", ""),
  _e("system config set-publish-approval", "Show or set the site's publish approval setting.", "show | set --approval required|not_required [--dry-run] [--json]", "operator", _DRY, ""),
  _e("system deployments start-rebuild", "Trigger an Amplify rebuild of the reader or staging site.", "(--reader | --staging) [--app-id ID] [--branch B]", "operator", "writes", ""),
  # ---- concepts / corpora -----------------------------------------------------------------------------------
  _e("knowledge concepts migrate-tags", "Operator: move legacy related_to concept tags to tagged_with. Dry run by default.", "[--site KEY | --corpus-key KEY[,KEY]] [--limit N] [--apply] [--json]", "operator", "unknown", ""),
  _e("knowledge concepts backfill-labels", "Operator: give every concept its language and its name rows (the names it is found by). Run once after the release that adds them; the stream consumer keeps them true afterwards. Dry run by default.", "[--limit N] [--apply] [--json]", "operator", "apply", ""),
  _e("knowledge concepts localize-labels", "Name one concept in other languages: the glossary, the house model and the bilingual judge make its label; a clean one is current, a held one raises a review request.", "(--concept NAME|#HASHTAG|NODEKEY --language TAG [--language TAG ...] | --needed [--language TAG ...] [--sweep] [--ceiling-usd N]) [--dry-run] [--json]", "operator", "dry-run", ""),
  _e("knowledge concepts list-labels", "Show every name of one concept in every language: role, text, origin, state.", "--concept NAME|#HASHTAG|NODEKEY [--json]", "both", "reads", ""),
  _e("system corpora check-local", "Show a corpus's local and cloud state.", "--corpus-key KEY [--config STEERING.yml] [--force] [--json]", "operator", "reads", ""),
  # ---- items ------------------------------------------------------------------------------------------------------
  # ---- editorial --------------------------------------------------------------------------------------------------
  _e("guidelines check-unchecked-drafts", "Check every unpublished draft version not yet checked.", "[--limit N] [--dry-run]", "operator", _DRY, ""),
  # ---- guidelines (the operation table, src/papyrus_content/images/operations.py, is the source of the flags; a test keeps these in step) -------------
  # ---- ratings (the operation table is the source of the flags; a test keeps these in step) -----------------------------------------------
  # ---- figures (render reads the site's design system and writes local files only) -------------------------------------
])

_ENTRIES.update(dict([
  # ---- ideas (the full text is `ideas.commands.USAGE`) ------------------------------------------------------------
  # ---- ops content: the rest (the text is in `papyrus_content.cli.print_usage`) ---------------------------------------
  _e("system pages project", "Project the site's pages from the content store (all pages, listings, item pages, one item, or reconcile).",
     "(--all | --listings | --item-pages | --reconcile [--dry-run] [--only SITE_RELATIVE_PREFIX] [--amplify-outputs PATH] | --item ITEM_ID [--unpublished] | --unpublished-items FILE) "
     "[--from-dir CONTENT_DIR] [--out DIR] [--static-dir DIR] [--knowledge-dir DIR] [--allow-deletions] [--bucket B] [--json]  (--dry-run exists only with --reconcile)",
     "operator", "writes", "publish"),
  _e("system pages create-renditions", "Create image renditions (sizes) for stored pictures. Signed in with no --function-name it needs no AWS login.",
     "(--backfill | --source SRC_PATH) [--dry-run] [--media-bucket B] [--function-name F] [--workers N] [--json]", "operator", _DRY, ""),
  _e("system content export-published", "Export published items as Markus files.", "--out DIR [--tenant ID] [--drafts] [--clean] [--allow-empty] [--bucket B] [--auth guest] [--json]", "operator", "local", ""),
  _e("system deployments upload-preview", "Upload a built preview folder to the preview bucket.", "--dir DIR [--bucket B] [--prefix preview/] [--json]", "operator", "writes", ""),
  _e("system content derive-markus", "Derive the Markus intermediate form of a Markdown file.", "(--file article.md | --stdin) [--emit-ir]", "operator", "reads", ""),
  _e("system content import-markus", "Import Markus files as items.",
     "--content-dir DIR [--article-dirs a,b] [--draft-dirs drafts=articles] [--aliases-file F] [--image-source-dir D] [--bucket B] [--tenant ID] [--no-publish] [--force] [--dry-run] [--rebuild-app-id ID] [--json]",
     "operator", _DRY, ""),
  _e("system content convert-bodies", "Convert stored bodies to the current format.", "[--models Item,PublishedItem] [--dry-run | --apply] [--json]  (a dry run unless --apply)", "operator", "unknown", ""),
  _e("system content adopt-tenant-data", "Adopt pre-tenant rows into a tenant; a dry run unless --apply.", "--tenant ID [--apply] [--json]", "operator", "unknown", ""),
  _e("system content backfill-tenant-id", "Stamp tenantId on rows written without one; a dry run unless --apply.", "--tenant ID [--models A,B] [--apply] [--json]", "operator", "unknown", ""),
  _e("system content convert-guideline-files", "One-time: convert this site's writing guidelines from one JSON document each to guideline files. A dry run that reports every lineage unless --apply; an admin who is a person applies it.",
     "[--apply] [--section KEY]... [--language TAG]...", "operator", "apply", ""),
  _e("system config check-schema", "Check that a GraphQL type has the named fields.", "[--type NAME] [--fields a,b]", "operator", "reads", ""),
]))

# ---- the remaining editorial groups (PPY-e509d3): ideas, editions, videos, readers, section and doctrine editing, maintenance and the rating review ------------------------------------
_ENTRIES.update(dict([
  _e("stories raise-rating-review", "Raise the day's one review of suggested ratings, or add Stories to it while it is open.",
     "--day TEXT --suggestions JSON [--input-file PATH] [--dry-run]", "both", _DRY, ""),
  _e("stories backfill-reference-links", "Operator backfill: link each Story to the References it used.", "--site KEY [--role consulted|cited|based_on] [--json] [--dry-run]", "operator", _DRY, ""),
  _e("ideas write-digest", "Digest recent References by section and Cyclotron label (not by concept cluster or link); writes a local file.",
     "--publication KEY [--since 7d] [--status accepted[,pending]] [--max-references N] [--excerpts] [--out DIR] [--json]", "both", "local", "ideas"),
  _e("ideas generate-from-digest", "Write private story ideas from a digest and file them at the idea stage. Needs a model key (OPENAI_API_KEY).",
     "--publication KEY [--digest ID|PATH | --since 7d [--status ...] [--excerpts]] [--max 5] [--store items|json] [--feedback FILE] [--model NAME] [--dedupe-threshold X] "
     "[--max-cost-usd 0.50] [--story-days N] [--out DIR] [--report FILE] [--json]  (--store json keeps the ideas as local files only)", "both", "writes", "ideas"),
  _e("ideas generate-from-trends", "File ideas from a weekly knowledge snapshot's trends. Needs a model key.",
     "--site KEY --snapshot PATH|URL [--store items|json] [--dry-run] [--max 3] [--trend-config FILE] [--model NAME] [--dedupe-threshold X] [--max-cost-usd 0.50] "
     "[--story-days N] [--exclude-host HOST ...] [--out DIR] [--report FILE] [--json]", "both", _DRY, "ideas"),
  _e("ideas generate-from-monitors", "File a cited story idea for accepted, monitored References that have none. Needs a model key.",
     "--site KEY [--corpus-key KEY] [--limit 3] [--since 7d] [--status accepted[,pending]] [--store items|json] [--dry-run] [--model NAME] [--dedupe-threshold X] "
     "[--max-cost-usd 0.50] [--story-days N] [--exclude-host HOST ...] [--out DIR] [--report FILE] [--json] [--packs-only | --single-only]", "both", _DRY, "ideas"),
  _e("ideas convert-old-proposals", "Move open story_draft Proposals to Stories at the idea stage; a dry run unless --write (needs an editor session).",
     "[--write] [--json]", "both", "reads", ""),
  _e("ideas export-decisions", "Editors' accept and decline decisions on generated ideas as JSON Lines for a Cyclotron (read only).", "[--out FILE]", "both", "reads", ""),
  _e("ideas choose-for-sections", "Select Stories for a feed or page by the site's signals.", "[options]  (see `docs/idea-selection.md`)", "both", "unknown", ""),
  _e("editions plan", "Plan an edition from the section budgets and the signals; prints the plan and writes nothing to the site.",
     "--date YYYY-MM-DD [--slug SLUG] [--section-budgets a:2,b:1] [--section-targets a,b] [--top-desks N] [--slots N] [--ratio X] [--max-assignments N] [--rotating-sections N] "
     "[--focus-categories a,b] [--context-profile NAME] [--target-system-type TYPE] [--category-key KEY] [--corpus-key KEY] [--signal-report FILE] [--json]", "both", "reads", ""),
  _e("editions dispatch-research", "Create research Assignments for an edition; writes unless --dry-run.",
     "--date YYYY-MM-DD [--section-budgets a:2,b:1] [--signal-report FILE] [--dry-run] [--json]  (the same planning flags as editions plan)", "both", _DRY, ""),
  _e("editions dispatch-reporting", "Create reporting Assignments for an edition; writes unless --dry-run.",
     "--date YYYY-MM-DD [--section-budgets a:2,b:1] [--signal-report FILE] [--dry-run] [--json]  (the same planning flags as editions plan)", "both", _DRY, ""),
  _e("editions purge", "Delete one edition or all of them, with or without their items; writes unless --dry-run.",
     "--mode edition-only|edition-and-items (--edition ID|SLUG|DATE | --all) [--dry-run] [--json]", "both", _DRY, ""),
  _e("videos render", "Render one article's narrated video in the dark and light themes.",
     "--article SLUG [--theme dark|light|both] [--from-article] [--provider openai] [--probe-only] [--edition-overview]", "both", "local", ""),
  _e("videos render-lead-stories", "Render the videos of the site's lead stories.", "[--slug SLUG] [--theme dark|light|both] [--jobs 3] [--from-article] [--dry-run] [--probe-only]", "both", "local", ""),
  _e("videos attach", "Upload a rendered video and attach it to its article.", "--article SLUG", "both", "writes", ""),
  _e("readers file-proposal", "File a proposal readers can vote on (it starts as a draft).",
     "--kind KIND --title TEXT (--body TEXT | --body-file FILE) [--summary LINE] [--target TYPE:ID ...] [--signals N --source TEXT] [--json]  (kinds: story_draft, new_concept, rename, merge, split, new_column, element_symbol)",
     "both", "writes", ""),
  _e("readers list-proposals", "List proposals, newest first (an editor or admin session).", "[--state STATE] [--json]  (states: draft, in_steering, editor_review, approved, declined, overridden_by_editor)", "editor", "reads", ""),
  _e("readers show-proposal", "Read one proposal with its history, flags, exclusions and text.", "PROPOSAL_ID [--json]", "editor", "reads", ""),
  _e("readers move-proposal", "Move a proposal to another state.", "PROPOSAL_ID --to STATE [--reason TEXT] [--result approved|declined] [--json]  (an operator may only move a draft to in_steering or declined)", "both", "writes", ""),
  _e("readers approve-proposal", "Approve a proposal in editor review; editors only.", "PROPOSAL_ID [--reason TEXT] [--json]", "editor", "writes", ""),
  _e("readers decline-proposal", "Decline a draft or a proposal in editor review; editors only.", "PROPOSAL_ID [--reason TEXT] [--json]", "editor", "writes", ""),
  _e("readers override-proposal", "Decide against the community's vote; the reason is public; editors only.", "PROPOSAL_ID --result approved|declined --reason TEXT [--json]", "editor", "writes", ""),
  _e("readers pin-proposal", "Pin a proposal so it is shown first; editors only.", "PROPOSAL_ID [--json]", "editor", "writes", ""),
  _e("readers unpin-proposal", "Unpin a proposal; editors only.", "PROPOSAL_ID [--json]", "editor", "writes", ""),
  _e("readers hold-proposal", "Hold a proposal so it cannot move; editors only.", "PROPOSAL_ID [--json]", "editor", "writes", ""),
  _e("readers release-proposal", "Release a held proposal; editors only.", "PROPOSAL_ID [--json]", "editor", "writes", ""),
  _e("readers exclude-votes", "Leave a group of votes out of a proposal's count; prints the exclusion id; editors only.", "PROPOSAL_ID --rule new-accounts-24h [--json]", "editor", "writes", ""),
  _e("readers restore-votes", "Count the votes an exclusion left out again; editors only.", "PROPOSAL_ID --exclusion EXCLUSION_ID [--json]", "editor", "writes", ""),
  _e("readers list-vote-alerts", "List proposals whose votes need an editor's look: vote spikes, new-account surges, community against AI; never published.", "[--json]", "editor", "reads", ""),
  _e("readers publish-proposals", "Ask the site to run the reader snapshot that publishes the proposals (only when the site sets proposals.publish).", "[--json]", "both", "writes", ""),
  _e("readers export-feedback", "Export reader comments and the ratings they explain as JSON Lines for the Cyclotron loop.", "[--since ISO_TIME] [--out FILE]", "both", "reads", ""),
  _e("knowledge sections import-from-file", "Reads the section seed file and adds each section the site lacks. A section that exists is never changed.", "[--config FILE] [--tenant ID]", "both", "writes", ""),
  _e("knowledge sections update", "Change a section's mission, policy, guidance or whether it shows.",
     "--id SECTION [--editorial-mission-file F] [--editorial-policy-file F] [--assignment-guidance-file F] [--kill-criteria-file F] [--enabled true|false] [--dry-run]", "both", _DRY, ""),
  _e("knowledge sections list-concepts", "List a section's core concepts.", "--section S", "both", "reads", ""),
  _e("knowledge sections link-concept", "Add a core concept to a section.", "--section S --concept NAME [--note TEXT] [--create [--display-name TEXT]] [--dry-run]", "both", _DRY, ""),
  _e("knowledge sections unlink-concept", "Remove a core concept from a section.", "--section S --concept NAME [--dry-run]", "both", _DRY, ""),
  _e("knowledge sections translate-labels", "Translate each named section's name and short description into the given languages and save them as the section labels the language's pages show. Clean ones are current; a held one raises a review request.",
     "(--language TAG [--language TAG ...] | --approved-file FILE [--reviewed-by TEXT]) [--descriptions-file FILE] [--section ID ...] [--dry-run] [--json]  (needs a model key and the operator lane)", "operator", _DRY, ""),
  _e("knowledge doctrine import-from-file", "One-time import of the publication's mission and policy: creates what is absent and never touches what exists.", "--config FILE", "both", "writes", ""),
  _e("knowledge doctrine update", "Set the publication's mission or policy from a Markdown file.", "--kind mission|policy --file MD [--dry-run]", "both", _DRY, ""),
  _e("system content recount-newsroom-summary", "Recount the newsroom summary record from the records the site holds.", "[--dry-run] [--json]", "both", _DRY, ""),
  _e("system content backfill-feed-fields", "Write the feed keys on records that predate them; a write needs the operator lane.", "[--dry-run] [--json]", "both", _DRY, ""),
  _e("system content backfill-operational-indexes", "Write the operational index keys on Assignments and import runs; a write needs the operator lane.", "[--dry-run] [--json]", "both", _DRY, ""),
  _e("system content prune-attachments", "Remove stored payloads whose owner record is gone.", "[--bucket B] [--prefix newsroom/payloads/] [--dry-run] [--json]", "both", _DRY, ""),
  _e("system messages repair-status", "Give Messages that have no status the active status.", "[--status active] [--max-scan N] [--dry-run] [--json]", "both", _DRY, ""),
  _e("system messages export-legacy-comments", "Export the legacy knowledge comments to a file.", "--output FILE", "both", "reads", ""),
  _e("system messages import-legacy-comments", "Import legacy knowledge comments as Messages.", "--input FILE [--dry-run]", "both", _DRY, ""),
  _e("system messages scrub-inline-content", "Remove inline content from Messages whose body is stored.", "[--message-id ID] [--message-kind KIND] [--max-scan N] [--dry-run]", "both", _DRY, ""),
  _e("system messages backfill-bodies", "Store the body of Messages that keep it inline.", "[--message-id ID] [--message-kind KIND] [--max-scan N] [--dry-run]", "both", _DRY, ""),
  _e("system messages backfill-note-bodies", "Store the body of note Messages that keep it inline.", "[--message-id ID] [--assignment-id ID] [--tavily-only true|false] [--dry-run]", "both", _DRY, ""),
  _e("system messages convert-insights-to-notes", "Convert legacy insight Messages and relations to notes.", "[--dry-run]", "both", _DRY, ""),
  _e("system pages write-home-page-snapshot", "Write the home page's data file of accepted and recommended References when it changed.",
     "[--site KEY] [--site-bucket B | --out DIR] [--static-dir DIR] [--auth user|iam] [--amplify-outputs FILE] [--dry-run] [--json]", "both", _DRY, ""),
  _e("system corpora register-catalog-in-batches", "Register a catalog's References in batches.", "--corpus-key KEY [--config FILE] [--dry-run]  (and the other flags it always took)", "both", _DRY, ""),
  _e("system corpora enrich-references-in-batches", "Run the post-ingestion enrichment over a corpus in batches.", "--corpus-key KEY [--dry-run]  (and the other flags it always took)", "both", _DRY, ""),
  _e("system site create-publication", "Create the backend's canonical publication (corpus) if it has none.", "--key KEY --name NAME", "both", "writes", ""),
]))
# --- operator and session groups (PPY-6326a5): the session commands, pods, system analysis, cyclotron, account and site, and the design system under figures ---
_PLAN = ("--profile KEY [--config STEERING.yml] [--corpus-key KEY] [--mode MODE] [--category-set ID] [--category-key KEY] [--full-corpus] [--override key=value ...] "
         "[--run-id ID] [--biblicus-workdir DIR] [--profiles FILE]")
_ENTRIES.update(dict([
  _e("login", "Sign in with Google in a browser; prints nothing secret. Runs ahead of the checkout guard and any --site check. "
     "On a machine with no browser (a headless or agent session) use --remote: it prints an approval address and a short code and waits up to 10 minutes while a person opens the address on another device, signs in with Google and approves; "
     "--expect-email EMAIL refuses, and stores nothing, unless that person approved; the site must publish a remote sign-in broker. "
     "--print-client only prints which sign-in client the site names (the last four characters of its id), its callback and whether remote login is offered, and signs in to nothing.",
     "SITE_HOST [--remote [--expect-email EMAIL]] [--print-client] [--all] [--config FILE] [--publication KEY]", "editor", "writes", "getting-started"),
  _e("logout", "Remove the local session and attempt provider revocation.", "[SITE_HOST ...] [--all] [--config FILE] [--publication KEY]", "editor", "writes", "getting-started"),
  _e("whoami", "Renew and print every signed-in site's session as JSON (or one site's). --no-renew prints what is stored locally, with no renewal and no call to the site.",
     "[SITE_HOST ...] [--all] [--no-renew] [--config FILE] [--publication KEY]", "editor", "reads", "getting-started"),
  _e("doctor", "Check the install, the sign-in and the site connection.", "[--offline]", "both", "reads", "getting-started"),
  _e("links", "Print the console link of a Story (one version, or the drawer), Reference, Concept, Assignment or review item. Hand the editor these links.",
     "[--story LINEAGE|SLUG [--version N|VERSION_ID]] [--reference REFERENCE_ID|LINEAGE] [--concept NAME|NODEKEY] [--assignment ID] [--review ID] [--console-url URL] [--json]", "both", "reads", "write-story"),
  # ---- pods (a folder of Markdown notes; src/papyrus/pod/) ---------------------------------------------------------------
  _e("pods create", "Start a level 1 pod in a folder: write context.jsonld (the id base) and the generated papyrus.context.jsonld. Changes no note; refuses a folder that already has context.jsonld.",
     "POD --id-base URL [--namespace URL]", "files", "local"),
  _e("pods generate-ids", "Print new permanent ids for notes, each the pod's id base and a random identifier (never made from a file name). Writes nothing.", "POD [N]", "files", "reads"),
  _e("pods check", "Report a pod's level and every problem: ids, types, keys, links, the context files. Reads only; exits 1 when there is any problem.", "POD", "files", "reads"),
  _e("pods build", "Refuses a pod that names a site (building a site from a pod is not part of papyrus pods yet); nothing is built.", "POD", "files", "reads"),
  _e("pods load", "Load a pod's notes into a site as private newsroom data under the pod's commit. In a pod with a site, a note whose front matter says stage: published is then published through the site's publish step "
     "(every publish rule still applies; a refused one is reported and the note stays loaded).", "POD [--dry-run] [--tenant ID]", "both", "dry-run"),
  # ---- system account (infra/account.yaml; src/papyrus/account/, infra/pipeline/account_definition.py) ------------------------------
  _e("system account plan", "Read the live AWS account against the account definition (infra/account.yaml) and say, for every stack, 'no changes' or the field and kind of drift (template, parameter, discovery). Read calls only: describe, get-template and the discovery lists.",
     "[--definition PATH] [--check]", "account", "reads"),
  _e("system account apply", "Plan the account as `system account plan` does, and say 'nothing to do' when every stack has no changes. This version applies nothing: when there are changes it lists them and exits 4. Read calls only.",
     "[--definition PATH]", "account", "reads"),
  _e("system account write-stacks-file", "Write infra/stacks.json, the deployer's config for the stacks the CloudFormation service role applies, from the account definition; --check compares without writing and exits 4 when the file is stale. No AWS call.",
     "[--definition PATH] [--check]", "account", "local"),
  # ---- system site: the Google sign-in secrets of a site repository (src/papyrus/operator/site_google_secrets.py) ----------------
  _e("system site set-google-secrets", "Store the Google client id and secret as the CMS app's Amplify secrets (SSM SecureString). Never prints a value.",
     "[--site PATH] [--profile NAME] [--account ID] [--region NAME] [--app-id ID] [--branch NAME] [--client-id ID] [--secret-stdin]  (--site is the site repository's infra/site.json, not a Papyrus site)", "aws-profile", "writes"),
  _e("system site check-google-secrets", "Report whether both Google secrets exist, their fingerprints, and whether the deployed Cognito Google provider uses the same client id. Shows no values.",
     "[--site PATH] [--profile NAME] [--account ID] [--region NAME] [--app-id ID] [--branch NAME]  (--site is the site repository's infra/site.json, not a Papyrus site)", "aws-profile", "reads"),
  _e("system newsroom hold", "Put a newsroom on hold for a move (on), lift the hold (off) or say whether it is held (status). While held, every write to the backend's tables and buckets is refused with a plain message; reading and the public pages work.",
     "<on|off|status> --outputs stack:NAME [--profile NAME] [--expect-account ID] [--region NAME] [--json]  (on is refused while a scheduled publish exists)", "aws-profile", "writes"),
  # ---- system analysis (corpus analysis profiles, reindex runs and the entity graph) ----------------------------------------------
  _e("system analysis list-profiles", "List the corpus analysis profiles: key, scope, default mode, corpus and title.", "[--profiles FILE] [--json]", "both", "reads"),
  _e("system analysis validate-profiles", "Check that the analysis profiles file is valid and say how many profiles it holds.", "[--profiles FILE]", "both", "reads"),
  _e("system analysis preview-reindex", "Show what a reindex of a corpus would run: the profile, the corpus, the effective parameters and the steps. Writes nothing to the site; --output writes the plan to a local file.",
     _PLAN + " [--output FILE]", "both", "local"),
  _e("system analysis check-entity-graph-run", "Check that an entity graph run has what it needs (the profile, the extraction snapshot, the corpus on this machine) and list what blocks it. Writes nothing.",
     "[--profile reference-entity-graph] [--config STEERING.yml] [--corpus-key KEY] [--override key=value ...] [--biblicus-workdir DIR] [--json]", "both", "reads"),
  _e("system analysis list-graph-artifacts", "List the imported graph artifacts of a corpus, newest first.", "[--corpus-key KEY] [--config STEERING.yml] [--json]", "both", "reads"),
  _e("system analysis check-entity-graph", "Check the entity graph against the accepted References: which are missing from it and which import runs they came from.",
     "[--corpus-key KEY] [--config STEERING.yml] [--json]", "both", "reads"),
  _e("system analysis create-reindex-assignment", "Create the Assignment that runs a reindex of a corpus. Writes unless --dry-run.",
     _PLAN + " [--section ID] [--actor NAME] [--output FILE] [--dry-run]", "operator", _DRY),
  _e("system analysis run-profile", "Run one analysis profile now: plan it, create its Assignment and execute it (the corpus is synced from storage first when the local catalog is missing or stale; "
     "--skip-sync-from-cloud or --sync-from-cloud overrides).", "--profile KEY [--config STEERING.yml] [--corpus-key KEY] [--override key=value ...] [--category-set ID] [--section ID] [--actor NAME] "
     "[--skip-sync-from-cloud | --sync-from-cloud]", "operator", "writes"),
  _e("system analysis run-assignment", "Run an analysis Assignment that was created earlier.", "--assignment ID [--run-id ID]", "operator", "writes"),
  _e("system analysis publish-graph-snapshot", "Publish an extraction snapshot as a graph artifact. A dry run previews it.",
     "--corpus-key KEY --snapshot EXTRACTOR:SNAPSHOT_ID [--item-id ID ...] [--max-items N] [--json] [--dry-run]", "operator", _DRY),
  _e("system analysis import-graph-artifact", "Import a graph artifact into the site's Concepts and relations. A dry run previews it.",
     "--import-run ID [--include-changes] [--chunk-size N] [--max-parallel N] [--fast-apply] [--resume] [--json] [--dry-run]", "operator", _DRY),
  # ---- system cyclotron (examples and promotion checks for the Cyclotron classifiers) ----------------------------------------------
  _e("system cyclotron export-priming", "Export a publication's editor labels as JSON Lines for a Cyclotron's priming import. Read only.",
     "--publication ID --corpus-key KEY [--include-unlabeled] [--out FILE]", "both", "reads"),
  _e("system cyclotron export-examples", "Export the decisions people made as labeled examples for a learning classifier. Read only.",
     "--classifier reference-link-fit|idea-pack-fit --corpus-id ID [--split train|held-out|all] [--held-out-share 0.3] [--out FILE]", "both", "reads"),
  _e("system cyclotron evaluate-promotion", "Compare a trained classifier version's held-out probabilities with the statistical promotion rule.",
     "--classifier reference-link-fit|idea-pack-fit --corpus-id ID --predictions FILE --store DIR [--held-out-share 0.3]", "both", "reads"),
  # ---- figures: the site's design system (tokens, fonts, mapping and worked examples, kept in the backend) -------------------------
  _e("figures show-design-system", "Show the design system the site stores: its version, roles, fonts, worked examples and figure settings (or that it has none). Also on the hosted papyrus tool.",
     "[--version N] [--json]", "both", "reads", "check-a-figure"),
  _e("figures download-design-system", "Write the stored design system into a folder, exactly as it was published (text verbatim, fonts as files, settings.json when set).",
     "DIR [--version N] [--force]  (DIR must be new or empty unless --force; the folder works as `figures render --design-system DIR`)", "both", "local", "check-a-figure"),
  _e("figures publish-design-system", "Publish a design system folder as the site's next design system version (a site repository does this at deploy). Checks it first; an unchanged folder makes no version.",
     "DIR --reason TEXT [--author-label NAME] [--dry-run]  (DIR holds mapping.json, its tokens file, the fonts it names, examples/NAME/figure.svg + figure.json, and an optional "
     "settings.json such as {\"requireDarkFigures\": true}; a folder with no settings.json keeps the site's settings; signed in the author is the person; "
     "--author-label is required on the operator lane)", "both", _DRY, "check-a-figure"),
]))
LANE_TEXT["aws-profile"] = ("none of the site lanes: no Papyrus site and no `papyrus login`; it uses your AWS CLI profile for the site repository's account.")
# --- end operator and session groups ---

# ---- drafted entries -----------------------------------------------------------------------------------------------

_READS = {"reads", "dry-run", "writes", "unknown", "local"}


def _drafted(path: str) -> Usage | None:
  found = GENERATED.get(path)
  if found is None:
    return None
  usage, writes = found
  words = ["papyrus", *path.split()]
  text = usage or ""
  if text.lower().startswith("papyrus "):
    tokens = text.split()
    index = 0
    while index < len(tokens) and index < len(words) and tokens[index] == words[index]:
      index += 1
    text = " ".join(tokens[index:])
  if not usage:
    text = "[options]  (this command's flags are not documented yet: read its section of docs/operator-cli.md or the command's source)"
  return Usage(path, "", text, "unverified", writes if writes in _READS else "unknown")


GROUP_ORDER = {
  "stories": ["list-scheduled", "suggest-publish-time", "suggest-links", "list-link-problems", "check-lenses", "measure-text", "add-note"],
  "pods": ["create", "generate-ids", "check", "build", "load"],
  "system account": ["plan", "apply", "write-stacks-file"],
  "system pages": ["rerender", "project", "inspect", "update-live", "create-renditions"],
}


GROUP_SUMMARIES = {
}
GROUP_SUMMARIES["pods"] = "A folder of Markdown notes as a pod: create, generate-ids, check, build and load. Only load signs in to a site."
GROUP_SUMMARIES["system account"] = "A customer's AWS account as one checked-in definition: plan and apply read the live account and report no changes or the drift; write-stacks-file writes the deployer's config from it."


def _legacy(path: list[str]) -> Usage | None:
  from .group_commands import COMMAND_USAGE

  if len(path) < 2:
    return None
  text = COMMAND_USAGE.get((path[-2], path[-1]))
  if not text:
    return None
  return Usage(" ".join(path), "", text, "unverified", "unknown")


def _registered(key: str) -> Usage | None:
  from papyrus_content.command_registry import GENERATED_CLI_COMMANDS, VERBS_BY_ROUTE
  from papyrus_content.registered_commands import usage_line

  for command in GENERATED_CLI_COMMANDS:
    if f"{command.group} {command.command}" == key:
      return Usage(key, VERBS_BY_ROUTE[command.route][0].summary, usage_line(command), "both", command.writes)
  return None


def usage_for_path(path: list[str]) -> Usage | None:
  """The usage entry of the command named by `path` (`["knowledge", "concepts", "search"]`), or None for a group or an unknown word."""
  key = " ".join(path)
  if key in _ENTRIES:
    return _ENTRIES[key]
  registered = _registered(key)
  if registered is not None:
    return registered
  legacy = _legacy(path)
  if legacy is not None:
    return legacy
  return _drafted(key)


def summary_for_path(path: list[str]) -> str:
  if " ".join(path) in GROUP_SUMMARIES:
    return GROUP_SUMMARIES[" ".join(path)]
  entry = usage_for_path(path)
  return entry.one_line() if entry is not None and entry.summary else ""


def has_documented_usage(path: list[str]) -> bool:
  entry = usage_for_path(path)
  return entry is not None and not entry.usage.startswith("[options]  (this command's flags are not documented yet")
