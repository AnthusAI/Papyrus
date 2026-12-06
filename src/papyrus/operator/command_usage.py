"""One table of every `papyrus` command's usage: what `--help`, a bare invocation and `papyrus <group>` print.

Each entry is keyed by the words that name the command (`"stories create"`, `"ops content publish"`) and holds a one-line
summary, the usage (flags), the lane and what the command does to the site:

* lane: `editor` (works signed in with `papyrus login`), `operator` (needs AWS credentials, named with `papyrus --auth iam`),
  `both`, or `unverified` (an entry drafted from the code that nobody has run on the editor lane yet: treat it as operator-only).
* writes: `reads` (never writes), `local` (writes only a local file), `dry-run` (writes unless `--dry-run`), `writes` (writes immediately, no `--dry-run`),
  `unknown` (drafted from the code: assume it writes immediately when the usage shows no `--dry-run`).

Hand-written entries here win over the drafted ones in `command_usage_generated.py`. A command with no entry at all still prints a
usage block that says so. `procedures/newsroom/tests/test_agent_cli_guide.py` fails when a route has no usage, and it checks every
`--flag` that `docs/agent-cli-guide.md` uses against the usage text printed here, so change an entry when you change a command.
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
  "unknown": "not stated for this command. If the usage shows no --dry-run, assume it writes immediately.",
}

_DRY = "dry-run"


def _e(path: str, summary: str, usage: str, lane: str, writes: str, guide: str = "") -> tuple[str, Usage]:
  return path, Usage(path, summary, usage, lane, writes, guide)


_ENTRIES = dict([
  # ---- references: find -------------------------------------------------------------------------------------------
  _e("automations adopt", "Name the standing responsibility an automation fills, so the runner enforces the agent policy for it (admin who is a person; sets no rung).",
     "--id AUTOMATION_ID --responsibility KEY [--dry-run] [--json]", "both", _DRY, ""),
  _e("automations attention", "List the runs that need a person: failed or outcome unknown, not yet acknowledged, oldest first (one indexed read).",
     "[--json]", "both", "reads", ""),
  _e("automations acknowledge", "Take one run off the attention list (clears its attention key; the run stays as history).",
     "--run RUN_ID [--dry-run] [--json]", "both", _DRY, ""),
  _e("references list", "List References, newest first (no stars filter: use `references search` or `stories list --min-stars`).",
     "[--status pending|accepted|rejected] [--order newest] [--limit N] [--corpus-key KEY] [--backend local|cloud]", "both", "reads", "find"),
  _e("references show", "Show one Reference by record id (`...-v1`) or lineage id.", "REFERENCE_ID | --reference REFERENCE_ID [--corpus-key KEY] [--backend local|cloud]", "both", "reads", "find"),
  _e("references text", "Read the captured text of a Reference (what the newsroom stored), a slice at a time, with its total length and whether the capture was cut.",
     "REFERENCE_ID | --reference REFERENCE_ID [--offset N] [--limit N] [--json]  (default --limit 20000 characters; --limit 0 reads to the end; exits 1 when nothing was captured)", "both", "reads", "find"),
  _e("references search", "Find References by words and meaning, rated or not, accepted or not.",
     "\"plain words\" [--show unrated|rated|accepted|rejected|all] [--limit N] [--cursor CURSOR] [--site HOST] [--json]", "editor", "reads", "find"),
  _e("references register", "Register a Reference in the local pod only (a developer's Kanbus pod; it does not touch a site).",
     "[--url URL] [--title TEXT] [--status pending] [--why TEXT] [--story ID] [--corpus-key KEY] [--id ID] [--backend local|cloud]", "operator", "writes", ""),
  # ---- references: file from URLs ---------------------------------------------------------------------------------
  _e("references make-catalog", "Turn a text file of URLs into a catalog.json (local file only; nothing is sent to a site).",
     "--input SOURCES_FILE --output CATALOG.json", "both", "local", "file-reference"),
  _e("references prepare-catalog", "Add steering-config defaults to a catalog. Needs a local steering config: do not use it signed in.",
     "--catalog CATALOG.json --output PREPARED.json --corpus-key KEY [--config STEERING.yml]", "operator", "local", "file-reference"),
  _e("references create-from-catalog", "File the catalog's sources as pending References. Safe to re-run: the id comes from the URL.",
     "--catalog CATALOG.json [--corpus-key PUBLICATION_KEY] [--status pending] [--ingestion-rationale TEXT] [--config STEERING.yml] [--dry-run]  "
     "(signed in, every item holds only source_uri, item_id, title, media_type, ingestion_rationale; set PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300)", "both", _DRY, "file-reference"),
  _e("references create-from-catalog-split", "Operator: split a catalog into research and news corpora, then register each.",
     "--catalog CATALOG.json [--config STEERING.yml] [--research-corpus-key KEY] [--news-corpus-key KEY] [--dry-run]", "operator", _DRY, ""),
  # ---- references: tag and link -----------------------------------------------------------------------------------
  _e("references link", "Link a Reference to another Reference or to a concept (the only way an editor makes a concept).",
     "--reference REF (--to-reference REF | --concept NAME [--create [--display-name TEXT]]) [--predicate related_to|cites|supports|contradicts] [--note TEXT] [--dry-run]  "
     "(a concept is linked with related_to only; no command updates or removes a link)", "editor", _DRY, "tag-and-link"),
  _e("references link-concept", "Tag a Reference with existing accepted concepts (edge tagged_with); never creates a concept.",
     "--reference ID|LINEAGE --concept NAME|#HASHTAG|NODEKEY [--concept ...] [--note TEXT] [--author-label NAME] [--dry-run] [--json]", "both", _DRY, "tag-and-link"),
  _e("references check-links", "List Reference concept tags that are not the official shape (legacy related_to, no public page).",
     "(--reference ID|LINEAGE | --corpus-id ID) [--json]", "both", "reads", "checks"),
  _e("references set-stars", "Rate a Reference as the signed-in person (a rating, not an accept or reject).",
     "--reference ID --stars 1-5|clear [--agent YOUR_NAME] [--dry-run]", "editor", _DRY, "tag-and-link"),
  _e("references set-section", "Set or clear the newsroom section of a Reference.",
     "--reference LINEAGE (--section NAME|SLUG|PUBLICATION#SLUG | --clear) [--agent YOUR_NAME] [--dry-run] [--json]", "both", _DRY, ""),
  _e("references auto-section", "Give each accepted Reference with no section (and no person's clear) the section the site cyclotron is sure of, by the threshold learned from the approved Section proof.",
     "[--config STEERING.yml] [--doctrine DOCTRINE.yml] [--all] [--worker NAME] [--dry-run] [--json]  (--doctrine is required unless --dry-run)", "both", _DRY, ""),
  _e("references approve", "Accept a pending Reference as the signed-in person.",
     "--reference ID [--agent YOUR_NAME] [--note TEXT] [--reason-code CODE] [--section SECTION_ID] [--dry-run]", "editor", _DRY, ""),
  _e("references reject", "Reject a Reference as the signed-in person; a rejection needs --note or --reason-code.",
     "--reference ID (--note TEXT | --reason-code CODE) [--agent YOUR_NAME] [--dry-run]", "editor", _DRY, ""),
  _e("references promote", "Promote a Reference into a section.", "REFERENCE --section SECTION [--actor-label NAME] [--dry-run]", "operator", _DRY, ""),
  _e("references suggest-links", "Suggest related References and concepts from the vector index, written as `suggested` links.",
     "--corpus-id ID --reference-id ID [--dry-run]  (needs PAPYRUS_S3_VECTOR_INDEX_ARN: fails signed in; editors use `stories suggest-links` and `knowledge concepts related`)",
     "operator", _DRY, "find"),
  _e("references auto-accept", "Run the router's automatic acceptance against one site.", "--site KEY [--corpus-key KEY] [--positive-label LABEL] [--precision P] [--latency-quantile Q] [--dry-run]", "operator", _DRY, ""),
  _e("references accept-linked", "Accept every pending Reference that is already linked to a Story, a concept or another Reference (the rule new links follow on their own).",
     "--corpus-key KEY[,KEY...] [--agent YOUR_NAME] [--dry-run] [--json]", "both", _DRY, ""),
  _e("references queue-predictions", "Queue a Cyclotron prediction for every pending Reference that has none.", "(--site KEY | --corpus-key KEY[,KEY...]) [--dry-run]", "operator", _DRY, ""),
  _e("references list-predictions", "List Cyclotron predictions for a corpus's References.", "--corpus-key KEY [--status STATUS] [--limit N] [--category-set ID] [--config STEERING.yml]", "operator", "reads", ""),
  # ---- stories ----------------------------------------------------------------------------------------------------
  _e("stories list", "List the Stories (each one's newest version, drafts included) of a stage, newest change first; the first column is the lineage id every other `stories` command takes.",
     "[--stage STAGE] [--section ID|SLUG|NAME] [--type article|post] [--stars N | --min-stars N | --max-stars N] [--sort updated|stars|rank] [--bucket day|week|none] [--limit N]",
     "both", "reads", "find"),
  _e("stories show", "Show one Story: headline, signals, stage moves, its References and notes.",
     "--story LINEAGE [--bucket day|week|none] [--json]", "both", "reads", "find"),
  _e("stories versions", "List a Story's saved versions (`LINEAGE-vN`); `ops content publish --id` takes one of these.", "--story LINEAGE", "both", "reads", "write-story"),
  _e("stories pull", "Write a Story's stored body and front matter to two files, exactly what `stories save-version` takes back. Read only.",
     "--story LINEAGE --body-file FILE --front-matter-file FILE [--version N] [--json]", "both", "reads", "write-story"),
  _e("stories create", "Create a Story. It always makes a new one (list first). --type sets the Story type (post, article); without it the site's default applies.",
     "--title TEXT [--type TYPE] [--section ID|SLUG|NAME] [--stage idea|assignment|reporting] [--summary TEXT] [--brief TEXT] [--reference REFERENCE_ID ...] [--with-assignment] [--actor-label NAME] [--dry-run]",
     "both", _DRY, "write-story"),
  _e("stories save-version", "Save the body and front matter as a new version (never publishes).",
     "--story LINEAGE --body-file FILE --reason TEXT [--front-matter-file FILE] [--author-label NAME] [--stage STAGE | --advance] [--outline] [--no-check] "
     "[--images DIR [--bucket B] [--identity-pool-id ID] [--require-dark-figures]] [--dry-run]  (signed in the author is the person; --author-label is required on the operator lane; a figure with no dark picture prints a figure-light-only warning, and the site's requireDarkFigures setting (design-system), --require-dark-figures or PAPYRUS_REQUIRE_DARK_FIGURES=1 refuses it; PAPYRUS_REQUIRE_DARK_FIGURES=0 overrides the setting)",
     "both", _DRY, "write-story"),
  _e("stories move", "Move a Story to a board stage. --stage published changes only the board stage and publishes no page.",
     "--story LINEAGE --stage STAGE [--reason TEXT] [--author-label NAME] [--dry-run]", "both", _DRY, "write-story"),
  _e("stories set-slug", "Give a Story a real address (a placeholder draft-<section>-<hash> slug cannot be published).",
     "--story LINEAGE|ID --slug lowercase-words [--force] [--no-trigger] [--dry-run]", "both", _DRY, "write-story"),
  _e("stories retire", "Take a Story down and redirect every address it was served at (301) to another published Story; --undo restores it.",
     "--story LINEAGE|ID (--redirect-to LINEAGE|ID | --undo) [--static-dir DIR] [--no-trigger] [--dry-run]  (prints each redirect as the public address readers use, from the site's projection.json in --static-dir; refuses an unpublished, missing, same or retired target; nothing is deleted)",
     "both", _DRY, "publish"),
  _e("stories schedule", "Publish a Story's newest version at a chosen time (once, by the normal publish path), or remove its schedule.",
     "--story LINEAGE (--at TIME | --clear) [--item VERSION_ID] [--json] [--dry-run]  (TIME: 2026-11-13 09:00 is read in the publication's time zone, 2026-11-13T09:00:00-05:00 or ...Z is exact; "
     "a time that does not exist there is refused and one that happens twice asks for the offset; needs publication.timeZone in the site's backend settings)", "editor", _DRY, "publish"),
  _e("stories schedule-list", "List the scheduled, overdue and blocked versions soonest first, of one Story or of the site between two times.",
     "[--story LINEAGE] [--from TIME] [--to TIME] [--state scheduled|publishing|blocked|overdue ...] [--json]", "editor", "reads", "publish"),
  _e("stories schedule-suggest", "Read only. The next time to schedule a Story, learned from the publication's own first-publication history (or why there is none yet).",
     "[--story LINEAGE] [--json]  (--story leaves that Story's own schedule out of the latest scheduled time)", "editor", "reads", "publish"),
  _e("stories set-stars", "Rate a Story as the signed-in person.", "--story LINEAGE --stars 0-5 [--agent YOUR_NAME] [--dry-run]  (0 clears the rating)", "editor", _DRY, "tag-and-link"),
  _e("stories link-concept", "Tag a Story with existing accepted concepts (edge tagged_with); never creates a concept.",
     "--story LINEAGE|SLUG --concept NAME|#HASHTAG|NODEKEY [--concept ...] [--note TEXT] [--author-label NAME] [--dry-run] [--json]", "both", _DRY, "tag-and-link"),
  _e("stories link-story", "Link a Story to other Stories or to accepted References (edge see_also).",
     "--story LINEAGE|SLUG (--to LINEAGE|SLUG [--to ...] | --reference REFERENCE_ID [--reference ...]) [--note TEXT] [--author-label NAME] [--dry-run] [--json]  "
     "(a pending Reference is refused and nothing is written)", "both", _DRY, "tag-and-link"),
  _e("stories link-reference", "Link a Story to a Reference it used (edge uses_evidence), with a role.",
     "--story LINEAGE --reference REFERENCE_ID --role consulted|cited|based_on [--note TEXT] [--citation-key KEY] [--author-label NAME] [--dry-run]", "both", _DRY, "tag-and-link"),
  _e("stories suggest-links", "Rank related articles, posts and References for a Story, with the command that links each.",
     "--story LINEAGE|SLUG [--kinds articles,posts,references] [--limit N] [--min-score S] [--include-linked] [--json]", "both", "reads", "find"),
  _e("stories check-links", "List Story links and concept tags that are not the official shape. Read only; fixing is out of scope.",
     "[--story LINEAGE|SLUG] [--json]", "both", "reads", "checks"),
  _e("stories lens-check", "Check a Story's audience lenses (people, agents, search, social); fix the findings before closing a lens step.",
     "--story LINEAGE [--lens people|agents|search|social] [--static WEB_DIRECTORY] [--json]  (--static defaults to PAPYRUS_SITE_STATIC_DIR)", "both", "reads", "checks"),
  _e("stories fact-check", "The Fact-check step: print the worklist of a Story's cited sources and passages, or check and record the filled-in answers (each source exists, a quoted line supports each passage, the most primary source).",
     "--story LINEAGE [--version N] [--worklist-file FILE] [--json]  |  --story LINEAGE [--version N] --record ANSWERS.yaml [--agent YOUR_NAME] [--dry-run] [--json]  "
     "(a source that refuses programs: save its text and give it as sourceTextFile; only a check with no finding is recorded and closes the step)", "both", _DRY, "checks"),
  _e("stories measure", "Plain measurements of a Story's text from Humanus: size, structure, sourcing and the change from another version. Guidance, never a limit. Read only.",
     "[--story LINEAGE] [--body-file FILE] [--front-matter-file FILE] [--language TAG] [--json]  (--story alone: the current version against the one before it; --body-file: a draft before it is saved, against the story's current version when --story is given; a draft with no --story needs --language)", "both", "reads", "checks"),
  _e("stories next", "Print each procedure step with its state, then what is next (the checklist).", "--story LINEAGE [--json]", "both", "reads", "checks"),
  _e("stories step", "Set one checklist step's state, or add a note to it.",
     "--story LINEAGE --step KEY [--state done|skipped|not_applicable|open] [--reason TEXT] [--note TEXT] [--evidence TEXT] [--actor-label NAME] [--agent NAME] "
     "[--on-instruction-of PERSON --quote TEXT] [--dry-run]  "
     "(skipped and not_applicable need --reason; a review step needs --note with the findings; an agent closes review_people or human_review only with --on-instruction-of and --quote)",
     "both", _DRY, "checks"),
  _e("stories note", "Add a person's note to a Story.",
     "--story LINEAGE (--body TEXT | --body-file FILE) [--summary TEXT] [--kind note|research_packet|reporting_context_packet|draft_note|editor_note] [--reference LINEAGE] [--version N] [--author-label NAME] [--dry-run]",
     "both", _DRY, ""),
  _e("stories agent-note", "Add an AI agent's note to a Story, shown labelled as AI.",
     "--story LINEAGE --agent NAME (--body TEXT | --body-file FILE) [--summary TEXT] [--reference LINEAGE] [--version N] [--dry-run]", "both", _DRY, ""),
  _e("stories assign-research", "Open a research assignment for an idea Story.",
     "--story LINEAGE (--direction TEXT | --direction-file FILE) [--type research.multi] [--title TEXT] [--actor-label NAME] [--dry-run]", "operator", _DRY, ""),
  _e("stories draft", "Draft a Story's body with the writing model.", "--story LINEAGE [--direction TEXT] [--dry-run]", "operator", _DRY, ""),
  _e("stories outline", "Outline a Story with the writing model.", "--story LINEAGE [--direction TEXT] [--dry-run]", "operator", _DRY, ""),
  _e("stories fire-triggers", "Deliver the stage-entry triggers for the Story's current stage and version.", "--story LINEAGE", "operator", "writes", ""),
  _e("stories checklist-backfill", "Add the procedure checklist to Stories that lack one.", "[--dry-run] [--stage STAGE ...] [--page-size N]", "operator", _DRY, ""),
  _e("stories repair-versions", "Repair a Story's version records.", "--story LINEAGE [--dry-run]", "operator", _DRY, ""),
  _e("stories head-index", "Fill in and check the head stage key (one row per Story in the head stage index). A dry run unless --apply.",
     "[--apply] [--dry-run] [--stage STAGE ...] [--rate N]  (a dry run unless --apply; --rate is writes a second, default 5)", "both", "apply", ""),
  _e("stories localize", "Ask for a translation of a published Story into one language: writes the translation request and runs the site's registered translation procedure (here with `--auth iam`, or through --automation). Never publishes.",
     "--story LINEAGE --language TAG [--procedure KEY] [--automation ID] [--openai-key-parameter SSM_PARAMETER] [--ceiling-usd N] [--dry-run]  (without --automation the run happens in this process: operator lane, key in OPENAI_API_KEY or the parameter)  |  --all (--language TAG | --all-languages) [--publish-clean] [--concurrency N] [--updated-since DATE|7d|1w] [--updated-before DATE|7d|1w] [--dry-run] [--json]  (every published primary-language Story with no up-to-date translation, optionally only those whose current published version was published in the range; one row per Story and language)", "both", _DRY, ""),
  _e("stories import-edition", "Save independently authored copy as an unpublished companion in a language family, with its own sources and editorial checklist. Never translates or publishes; refuses existing editions and in-flight translation work.",
     "--story LINEAGE --language TAG --body-file FILE --front-matter-file FILE --written-by NAME --author-kind agent|person --reason TEXT [--dry-run] [--json]", "both", _DRY, ""),
  _e("stories import-translation", "Attach finished copy, written by a person or another agent, as the translation of a published Story: an unpublished version whose every block is pinned to the writer (a later translation run keeps it), checked with the parity, glossary and language rules and no model. A copy that does not line up block for block, or changes a link, credit or figure, is refused; an error finding leaves its checked-against-the-original step open. Never publishes.",
     "--story LINEAGE --language TAG --body-file FILE [--front-matter-file FILE] --written-by NAME [--drafting-by-ai] --reason TEXT [--dry-run] [--json]  (FILE is Markdown with the English's blocks in order; the front matter is YAML with title, dek, and blurb and imageAlt when the English has them)", "both", _DRY, ""),
  _e("stories correct-translation", "Save a correction of a translation as a new version whose edited blocks are pinned to the person (a later translation run keeps them while the English is unchanged); with --author-kind agent they stay the machine's. The approver is metadata only, never on the page. A draft unless --publish.",
     "--story LINEAGE --language TAG --edits-file FILE --edited-by PERSON --reason TEXT [--author-kind person|agent] [--approved-by PERSON] [--publish [--verify]] [--dry-run] [--json]  (FILE is [{\"from\": \"old wording\", \"to\": \"new wording\", \"every\": false}]; the old wording must occur once unless every is true)", "both", _DRY, ""),
  _e("stories languages", "Write the language and the language group on every Item row written before those fields existed (the site's primary language).",
     "[--dry-run] [--rate N]  (--rate is writes a second, default 5)", "both", _DRY, ""),
  _e("stories decks", "Bring every Item's and published row's deck column to the dek its front matter holds. Writes only the derived column.",
     "[--dry-run] [--rate N]  (--rate is writes a second, default 5)", "both", _DRY, ""),
  _e("reviews index-backfill", "Write the review state key on every review request stored before the state index existed, once, after the deploy that adds it. A dry run unless --apply.",
     "[--apply]", "operator", "apply"),
  _e("stories backfill-published-dates", "Give published Stories their first publication time and the served version's publish time, from what their versions recorded. A dry run unless --apply.",
     "[--apply] [--dry-run] [--rate N]  (a dry run unless --apply; --rate is writes a second, default 5)", "both", "apply", ""),
  _e("stories repair-image-paths", "Repair image paths in a Story's versions. Read only unless you pass --write.", "--story LINEAGE [--write] [--bucket B] [--identity-pool-id ID]", "operator", "reads", ""),
  # ---- knowledge --------------------------------------------------------------------------------------------------
  _e("knowledge concepts search", "Find accepted concepts by meaning (name matches first, duplicates flagged). Free text needs OPENAI_API_KEY in this shell.",
     "\"free text\" [--limit N] [--json] | --list [--json]  (--list prints every accepted concept and needs no key)", "both", "reads", "find"),
  _e("knowledge concepts related", "List the concepts near a concept: confirmed links, aliases, co-occurrence. Needs no key.",
     "--concept NAME|#HASHTAG|NODEKEY [--limit N] [--json]", "both", "reads", "find"),
  _e("knowledge concepts import-types", "Operator: import the relation-type vocabulary. Writes immediately.", "[--config FILE]", "operator", "writes", ""),
  _e("knowledge concepts backfill", "Operator: backfill concept relations.", "[--config FILE] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities list", "List concepts (about 100 generated ones by default). It cannot search: use `knowledge concepts search`.",
     "[--status accepted|generated|rejected|all] [--kind KIND] [--query TEXT] [--import-run ID] [--limit N] [--counts]  (--status defaults to generated: add --status accepted to see the concepts you can tag with)", "both", "reads", "find"),
  _e("knowledge entities link", "Link two concepts with a related_to link and the words that say how they relate.",
     "--key CONCEPT --to CONCEPT --note TEXT [--dry-run]  (CONCEPT is a node key, node id or lineage id; running it again replaces the words)", "editor", _DRY, "tag-and-link"),
  _e("knowledge entities accept", "Accept a generated concept.", "--key KEY --actor ai|human [--actor-name N] [--keep-links-unconfirmed] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities reject", "Reject a generated concept.", "--key KEY --actor ai|human [--actor-name N] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities rename", "Rename a concept.", "--key KEY --name NEW_NAME --actor ai|human [--actor-name N] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities alias", "Add an alias to a concept, or take one off.", "--key KEY (--add NAME | --remove NAME) --actor ai|human [--actor-name N] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities describe", "Set a concept's description.", "--key KEY --text DESCRIPTION --actor ai|human [--actor-name N] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities accept-description", "A person accepts the description a concept already has.", "--key KEY --actor human [--actor-name N] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities page", "Decide whether a concept has a public page.", "--key KEY --set yes|no|machine --actor ai|human [--actor-name N] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities retype", "Change a concept's kind.", "--key KEY --kind KIND --actor ai|human [--actor-name N] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge entities add", "Create an accepted concept (or find it), add its aliases, and tag Disambiguation when a name is ambiguous across kinds. Refuses a duplicate of an accepted concept.",
     "--kind KIND --name NAME [--alias A ...] --actor ai|human [--actor-name N] [--corpus-key K | --corpus-id ID] [--dry-run]  (repeat --alias for each other name)", "operator", _DRY, "tag-and-link"),
  _e("knowledge entities merge", "Merge a duplicate concept into the one that stays: its names become aliases, its mentions and relations move, it is superseded.",
     "--from KEY --into KEY --actor ai|human [--actor-name N] [--dry-run]  (afterwards: entities registry, snapshot, wiki sync)", "operator", _DRY, "tag-and-link"),
  _e("knowledge entities duplicates", "List the pairs of accepted concepts in which one duplicates the other, with the rule and the merge command. Read only.",
     "[--kind KIND] [--json]", "operator", "reads", "tag-and-link"),
  _e("knowledge entities registry", "Write the entity registry JSON for `knowledge extract-entities --registry`.", "--out FILE [--vocabulary FILE]", "operator", "reads", ""),
  _e("knowledge clusters list", "List topic clusters.", "[--status proposed|accepted|rejected|all] [--limit N] --actor ai|human", "operator", "reads", ""),
  _e("knowledge relations list", "List typed relations between concepts.", "[--state proposed|accepted|rejected|all] [--limit N] --actor ai|human", "operator", "reads", ""),
  _e("knowledge query", "Query the shared knowledge engine: ranked records around a query text or anchors. Prints one JSON object; with no query it still succeeds, with an empty one.",
     "(--query TEXT | --anchor KIND:ID [--anchor ...] | --input FILE|-) [--profile researcher|reporter|reporting|editor|reviewer|chat] [--format structured|markdown|both] "
     "[--site HOST] [--max-tokens N] [--depth N] [--top-k N] [--include-kind KIND ...] [--exclude-kind KIND ...] [--execution auto|remote|local]",
     "both", "reads", "find"),
  # ---- ops content ------------------------------------------------------------------------------------------------
  _e("ops content publish", "Publish a saved version (the page goes live after the build; nothing purges the CDN).",
     "(--id LINEAGE-vN | --slug SLUG [--section KEY]) [--dry-run] [--verify [--verify-seconds N]] [--no-trigger] [--rebuild-app-id ID] [--rebuild-branch B] [--json]  "
     "(--id is the VERSION id, not the lineage id; exit 3 checklist open, 4 page not built, 5 still building, 6 cache not purged, 7 page stale)", "both", _DRY, "publish"),
  _e("ops content unpublish", "Take a published item off the site.", "(--id ITEM_ID | --slug SLUG [--section KEY]) [--dry-run] [--verify] [--no-trigger] [--json]", "both", _DRY, "publish"),
  _e("ops content update-live", "Re-project one Story, purge exactly its pages and the index pages that list it, check the live page.",
     "--story LINEAGE [--run] [--force-paths N] [--verify-seconds N] [--dry-run] [--json]  (without --run a wide purge stays a dry run)", "both", _DRY, "publish"),
  _e("ops content rerender", "Rebuild pages from the deployed hooks, then purge what was written (--no-invalidate: do not purge).",
     "(--story LINEAGE | --indexes | --all) [--no-invalidate] [--status] [--dry-run] [--json]  (the job is followed to the end: exit 0 done, 1 failed, 5 still running or outcome not known, neither a failure; --status asks once where the job stands)", "both", _DRY, "publish"),
  _e("ops content refresh", "Purge exact pages at the edge now (both URL forms and the Markdown twin); never the whole site.",
     "(--path PATH [--path PATH ...] | --story LINEAGE | --indexes) [--run] [--force-paths N] [--dry-run] [--json]  (over 5 paths is a dry run until --run; over 25 refused without --force-paths N)",
     "both", _DRY, "publish"),
  _e("ops content inspect-page", "Read only unless --fix: the record, the stored page and what the edge serves, with one verdict.",
     "(--path PATH | --story LINEAGE) [--fix] [--run] [--force-paths N] [--json]", "both", "reads", "publish"),
  _e("ops content inspect", "Check GraphQL reachability and the AWS identity (operator lane).", "", "operator", "reads", ""),
  _e("ops content list", "List published articles.", "articles", "operator", "reads", ""),
  _e("ops content publish-gate", "Show or set the site's publish approval setting.", "show | set --approval required|not_required [--dry-run] [--json]", "operator", _DRY, ""),
  _e("ops content rebuild", "Trigger an Amplify rebuild of the reader or staging site.", "(--reader | --staging) [--app-id ID] [--branch B]", "operator", "writes", ""),
  # ---- ops relations / corpora -----------------------------------------------------------------------------------
  _e("ops relations import-types", "Import the relation-type vocabulary. Applies immediately: there is no --dry-run.", "[--config FILE]", "operator", "writes", ""),
  _e("ops relations backfill", "Backfill concept relations.", "[--config FILE] [--dry-run]", "operator", _DRY, ""),
  _e("knowledge concepts migrate-concept-tags", "Operator: move legacy related_to concept tags to tagged_with. Dry run by default.", "[--site KEY | --corpus-key KEY[,KEY]] [--limit N] [--apply] [--json]", "operator", "unknown", ""),
  _e("sections labels", "Translate each named section's name and short description into the given languages and save them as the section labels the language's pages show. Clean ones are current; a held one raises a review request.", "(--language TAG [--language TAG ...] | --approved-file FILE [--reviewed-by TEXT]) [--descriptions-file FILE] [--section ID ...] [--dry-run] [--json]", "operator", "dry-run", ""),
  _e("knowledge concepts label-backfill", "Operator: give every concept its language and its name rows (the names it is found by). Run once after the release that adds them; the stream consumer keeps them true afterwards. Dry run by default.", "[--limit N] [--apply] [--json]", "operator", "apply", ""),
  _e("ops relations label-backfill", "Same as `papyrus knowledge concepts label-backfill`.", "[--limit N] [--apply] [--json]", "operator", "apply", ""),
  _e("knowledge concepts localize", "Name one concept in other languages: the glossary, the house model and the bilingual judge make its label; a clean one is current, a held one raises a review request.", "(--concept NAME|#HASHTAG|NODEKEY --language TAG [--language TAG ...] | --needed [--language TAG ...] [--sweep] [--ceiling-usd N]) [--dry-run] [--json]", "operator", "dry-run", ""),
  _e("ops relations localize", "Same as `papyrus knowledge concepts localize`.", "(--concept NAME|#HASHTAG|NODEKEY --language TAG [--language TAG ...] | --needed [--language TAG ...] [--sweep] [--ceiling-usd N]) [--dry-run] [--json]", "operator", "dry-run", ""),
  _e("knowledge concepts labels", "Show every name of one concept in every language: role, text, origin, state.", "--concept NAME|#HASHTAG|NODEKEY [--json]", "both", "reads", ""),
  _e("ops relations labels", "Same as `papyrus knowledge concepts labels`.", "--concept NAME|#HASHTAG|NODEKEY [--json]", "both", "reads", ""),
  _e("ops relations migrate-concept-tags", "Operator: move legacy related_to concept tags to tagged_with. Dry run by default.", "[--site KEY | --corpus-key KEY[,KEY]] [--limit N] [--apply] [--json]", "operator", "unknown", ""),
  _e("ops relations related", "Same as `papyrus knowledge concepts related`.", "--concept NAME|#HASHTAG|NODEKEY [--limit N] [--json]", "both", "reads", "find"),
  _e("ops relations search", "Same as `papyrus knowledge concepts search`.", "\"free text\" [--limit N] [--json] | --list", "both", "reads", "find"),
  _e("ops corpora status", "Show a corpus's local and cloud state.", "--corpus-key KEY [--config STEERING.yml] [--force] [--json]", "operator", "reads", ""),
  # ---- items ------------------------------------------------------------------------------------------------------
  _e("items link-references", "Operator backfill: link each Story to the References it used.", "--site KEY [--role consulted|cited|based_on] [--json] [--dry-run]", "operator", _DRY, ""),
  # ---- editorial --------------------------------------------------------------------------------------------------
  _e("editorial check-version", "Run the editorial rules on a saved version and store the result with it.", "--item LINEAGE-vN [--json]", "both", "writes", "checks"),
  _e("editorial check", "Check a draft file against the site's editorial policies (read only).", "--draft FILE [--story LINEAGE] [--section KEY] [--language TAG] [--pack FILE] [--output FILE]", "both", "reads", ""),
  _e("editorial check-drafts", "Check every unpublished draft version not yet checked.", "[--limit N] [--dry-run]", "operator", _DRY, ""),
  _e("editorial languages", "Show how the site serves its languages (public, URL prefix, slug policy per language), enable or disable a language, or change them. The same rules as Administration > Editorial checks.",
     "[--enable TAGS] [--disable TAGS] [--set-public TAGS] [--set-prefix TAG=PREFIX] [--set-slug TAG=POLICY] [--set-segment TAG:SEGMENT=TRANSLATED] [--auto on|off] [--auto-automation ID] [--auto-publish on|off] [--dry-run] [--json]", "both", _DRY, ""),
  _e("editorial suggest", "Rewrite options for one finding or a passage; never edits the draft.", "--draft FILE [--finding-id ID] [--select N] [--note TEXT] [--story LINEAGE] [--section KEY] [--language TAG]", "both", "reads", ""),
  # ---- sign-in ----------------------------------------------------------------------------------------------------
  _e("login", "Sign in with Google in a browser; prints nothing secret.", "SITE_HOST", "editor", "writes", "orientation"),
  _e("logout", "Remove the local session and attempt provider revocation.", "[SITE_HOST]", "editor", "writes", "orientation"),
  _e("whoami", "Renew and print every signed-in site's session as JSON (or one site's).", "[SITE_HOST]", "editor", "reads", "orientation"),
  _e("auth", "Inspect the selected session without opening a browser: `auth status`.", "status", "editor", "reads", "orientation"),
  _e("doctor", "Check the install, the sign-in and the site connection.", "[options]", "both", "reads", "orientation"),
  _e("links", "Print the console link of a Story (one version, or the drawer), Reference, Concept, Assignment or review item. Hand the editor these links.",
     "[--story LINEAGE|SLUG [--version N|VERSION_ID]] [--reference REFERENCE_ID|LINEAGE] [--concept NAME|NODEKEY] [--assignment ID] [--review ID] [--console-url URL] [--json]", "both", "reads", "write-story"),
  _e("today", "What only a person can move (Waiting for you, Needs attention, each with its one action) and what is due today in the site's time zone, then what the system did on one day: runs per responsibility by outcome (each a mark and words), the reasons for nothing to do, the agents that did not run, and cost. Read only, by index.",
     "[--day YYYY-MM-DD] [--time-zone ZONE] [--runs] [--json] [--site HOST]", "editor", "reads", "orientation"),
  _e("guide", "Print the agent CLI guide, or one task's section of it.", "[TASK | --list]", "both", "reads", ""),
  # ---- pod (a folder of Markdown notes; src/papyrus/pod/) ---------------------------------------------------------------
  _e("pod init", "Start a level 1 pod in a folder: write context.jsonld (the id base) and the generated papyrus.context.jsonld. Changes no note; refuses a folder that already has context.jsonld.",
     "POD --id-base URL", "files", "local"),
  _e("pod id", "Print new permanent ids for notes, each the pod's id base and a random identifier (never made from a file name). Writes nothing.", "POD [N]", "files", "reads"),
  _e("pod check", "Report a pod's level and every problem: ids, types, keys, links, the context files. Reads only; exits 1 when there is any problem.", "POD", "files", "reads"),
  _e("pod build", "Refuses a pod that names a site (building a site from a pod is not part of papyrus pod yet); nothing is built.", "POD", "files", "reads"),
  _e("pod load", "Load a pod's notes into a site as private newsroom data under the pod's commit. In a pod with a site, a note whose front matter says stage: published is then published through the site's publish step (every publish rule still applies; a refusal is reported for that note, never forced); a private pod never publishes. --dry-run prints the plan and writes nothing; a pod with any problem is refused whole.",
     "POD [--dry-run] [--tenant ID]", "both", "dry-run"),
  # ---- account (infra/account.yaml; src/papyrus/account/, infra/pipeline/account_definition.py) -----------------------------------------
  _e("account plan", "Read the live AWS account against the account definition (infra/account.yaml) and say, for every stack, 'no changes' or the field and kind of drift (template, parameter, discovery). Read calls only: describe, get-template and the discovery lists; no change set is created and nothing is asked. Exits 0 (also on drift), or 4 on drift or a pending change with --check, 3 when the AWS sign-in has expired, 2 for a refusal.",
     "[--definition PATH] [--check]", "account", "reads"),
  _e("account up", "Plan the account as `account plan` does, and say 'nothing to do' when every stack has no changes. This version applies nothing: when there are changes it lists them and exits 4. Read calls only.",
     "[--definition PATH]", "account", "reads"),
  _e("account render", "Write infra/stacks.json, the deployer's config for the stacks the CloudFormation service role applies, from the account definition; --check compares without writing and exits 4 when the file is stale. No AWS call.",
     "[--definition PATH] [--check]", "account", "local"),
  # ---- agents (definition files; src/papyrus_content/agent_definitions/) -----------------------------------------------------------------
  _e("agents validate", "Check a folder of agent definition files (one <id>.yaml each) with no network and no model: every line of the 11-point template filled, known operations and responsibilities, and a site that only adds to a core definition. Exits 2 when any is refused, naming each by definition and line.",
     "--dir DIR [--core DIR]", "files", "reads"),
  _e("agents apply", "Apply the agent definitions to the site as its deploy does, after the procedures are registered: validate them, then make each the registered copy on its automation (created disabled; the same digest writes nothing) and retire any gone from Git. Never writes the agent policy document and never adopts an automation: a new agent arrives at the rung off. --check exits 2 on any difference from Git.",
     "[--dir DIR] [--core DIR] [--root DIR] [--site-registry FILE] [--dry-run | --check]", "operator", "dry-run"),
  _e("agents schedules", "Make the site's schedule group agree with the applied definitions, as the deploy does right after agents apply: one EventBridge Scheduler entry for each switched-on, not-retired agent that names a schedule (its cron expression in its time zone, the site's wake queue as the only target), and no entry that no agent names. A timer only raises a wake; the run re-checks the policy and the pause. Never touches an entry whose name does not start agent-. --check exits 2 on any difference.",
     "--site SITE [--dry-run | --check]", "operator", "dry-run"),
  _e("agents listeners", "Write the site's listener index as the deploy does right after agents schedules: one small document, derived from the agent definitions in Git, that says which agents listen for which change, so the Item change feed finds them without listing the Automation table. The same definitions write nothing; a changed set writes the next version. It holds no rung, pause or budget. --check exits 2 when the index differs.",
     "[--dir DIR] [--core DIR] [--root DIR] [--dry-run | --check]", "operator", "dry-run"),
  _e("agents set-rung", "Set how far one agent may go on this site (off, observe, propose, draft, prepare, publish_soft, publish_auto): writes its rung into the agent policy document as a new version with who, when and why. Admin who is a person only. A dry run that prints the policy entry before and after unless --apply. Refuses an unknown rung, a rung above what the agent's definition needs, and publish_auto while a hard floor forbids it.",
     "--id AGENT --rung RUNG --reason TEXT [--scope DIMENSION=VALUE]... [--dir DIR] [--core DIR] [--apply]", "editor", "apply", ""),
  _e("agents evidence", "What a person sees before raising an agent's rung: from the decisions people recorded on what it proposed (review answers; for the rating agent, Stories a person rated that it had suggested stars for), how many were accepted, changed or rejected, the agreement with its 95% interval, and whether it is ready to promote (the lower bound meets the target). For the rating agent it breaks the changes down by direction (raised, lowered) and by section. By default only decisions since the agent's current rung began. Reads indexes only; it never changes a rung.",
     "--id AGENT [--target SHARE] [--all-rungs] [--dir DIR] [--core DIR]", "editor", "reads", ""),
  _e("agents set-budget", "Set the site's AI budget for paid agent work (an amount in US dollars for each day, week or month): a new version of the agent policy with who, when and why. Admin who is a person only. At the budget paid wakes wait for the next cycle and one flag a cycle is raised; --apply also puts the waiting wakes back on the queue, oldest first, and each re-checks the new budget. A dry run that prints the budget before and after and the waiting wakes unless --apply. With --agent and --per-run it sets one agent's budget for a single run instead, which never stops a run: a run over it raises one flag with the figures, as a run far above the agent's own cost history does.",
     "--amount USD --period day|week|month --reason TEXT [--apply] | --agent RESPONSIBILITY --per-run USD --reason TEXT [--apply]", "editor", "apply", ""),
  # ---- agents poke-in (the operation table is the source of the flags; a test keeps these in step) -------------------------------------------
  _e("agents pause", "Pause one agent (--agent, its name in the agent policy) or every agent on the site, with a reason: a new version of the agent policy with who, when and why. The runner reads the policy at the start of every run, so the next run starts nothing and its record says paused. Admin who is a person only.",
     "[--agent RESPONSIBILITY] --reason TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  _e("agents resume", "Resume one agent or the site, with a reason, and send once each change wake the pause stopped (one per subject, found through the run index from when the pause began); a timer's skipped ticks stay skipped. Admin who is a person only.",
     "[--agent RESPONSIBILITY] --reason TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  _e("agents pauses", "Show what is paused on the site: the site and each agent the agent policy names, with who paused it, when and why. An admin reads the policy document.",
     "[--input-file PATH]", "editor", "reads", ""),
  _e("agents wake", "Wake one agent now for one subject: its latest wake for that subject goes on the site's wake queue again and runs once, re-reading the subject. Editor or admin who is a person.",
     "--agent AGENT --subject SUBJECT --reason TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  _e("agents redirect", "Redirect one agent for one subject: its latest wake for that subject goes on the site's wake queue again with your instruction (--say), and the run is given the instruction as steering, as written, and re-reads the subject. A paused agent starts nothing. Editor or admin who is a person.",
     "--agent AGENT --subject SUBJECT --say TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  _e("agents writes", "List what one run wrote, in the order it wrote it and in words: the records it changed, from the run's own record (names and ids, never text). Changes nothing. A run that did not complete, or whose agent does not list its writes, has none to show.",
     "--run RUN_ID [--input-file PATH]", "editor", "reads", ""),
  _e("agents undo", "Undo one run: take back what it wrote where the records still stand as the run left them (a rating suggestion taken off the Story, a Story taken out of the day's review, a Delivery that had not gone withdrawn), leave alone what somebody changed since, and list what cannot be taken back (a sent email, a post, anything the run record does not describe) without touching it. Safe to run again. Who and why are kept on the run record. --dry-run lists the run's writes instead. Editor or admin who is a person.",
     "--run RUN_ID --reason TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  _e("agents wake-overdue", "Wake now one Overdue record that a follow-up timer wakes (a Delivery, or a soft review's deadline; Today lists them): its timer's wake goes on the site's wake queue again, with the same key, and runs once. Refused, sending nothing, when the record is not Overdue. Editor or admin who is a person.",
     "--record Delivery|ReviewRequest --id ID --reason TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  # ---- guidelines (the operation table, src/papyrus_content/images/operations.py, is the source of the flags; a test keeps these in step) -------------
  _e("guidelines show", "Read a kind of guidelines (writing, image, video) for the site or one section: the stored document, its version, and the version id to pass to save.",
     "--kind KIND [--section KEY] [--language TAG] [--version N] [--input-file PATH]", "editor", "reads", "guidelines"),
  _e("guidelines resolve", "Print the effective guidelines for the site, or a section laid over it, and for one language (its overlays laid on top), with where every field came from.",
     "--kind KIND [--section KEY] [--language TAG] [--channel NAME] [--input-file PATH]", "editor", "reads", "guidelines"),
  _e("guidelines diff", "Show what saving a document would change, field by field and for binding rules; saves nothing.",
     "--kind KIND [--section KEY] [--language TAG] (--file PATH | --dir DIR) [--input-file PATH]", "editor", "reads", "guidelines"),
  _e("guidelines save", "Save a document, or for writing guidelines the guideline files of a folder, as the next version of its kind and scope. Admins only; a binding-rule change needs a person.",
     "--kind KIND [--section KEY] [--language TAG] (--file PATH | --dir DIR) --reason TEXT --expected-current-version-id ID|none [--input-file PATH] [--dry-run]  "
     "(--dry-run prints the diff and saves nothing; an agent that changes a binding rule is refused with human_required)", "editor", _DRY, "guidelines"),
  _e("guidelines check", "Check files against the guideline files in a folder (one folder per guideline, each with GUIDELINE.md) with no network and no model: listed words, patterns and lengths are decided; a rule that needs judgement is listed as not checked offline. Exits 1 when an error guideline finds something.",
     "--dir DIR [--scope section/ID|channel/NAME]... [--language TAG] FILE...", "both", "reads", "guidelines"),
  _e("guidelines export", "Write the guideline files of a kind (writing) to a folder, byte for byte as they were saved. Reads the site; changes nothing there.",
     "--kind KIND --dir DIR [--section KEY] [--language TAG] [--version N]", "editor", "reads", "guidelines"),
  _e("guidelines convert", "One-time: convert this site's writing guidelines from one JSON document each to guideline files. A dry run that reports every lineage unless --apply; an admin who is a person applies it.",
     "[--apply] [--section KEY]... [--language TAG]...", "editor", "apply", "guidelines"),
  _e("guidelines history", "List the versions of a kind of guidelines, newest first, with who changed it and why.",
     "--kind KIND [--section KEY] [--language TAG] [--channel NAME] [--input-file PATH]", "editor", "reads", "guidelines"),
  # ---- announcements (the operation table is the source of the flags; a test keeps these in step) ------------------------------------------
  _e("announcements where", "Where a Story was announced: each Announcement that announces it, one line for each live Delivery, with its review, what it waits for and what needs a person (Overdue, Outcome unknown).",
     "STORY_LINEAGE [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements recent", "The Announcements list: Announcements newest first, one line for each live Delivery, and every Delivery that is overdue. A page is a size; --before takes the last page's next value.",
     "[--limit N] [--before TEXT] [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements explain", "Why a Story was or was not announced, for each channel, naming the rule; or what a Delivery's draft read (--delivery). Reads the rules and writes nothing.", "(--story STORY_LINEAGE | --delivery DELIVERY_ID) [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements dry-run", "Build the exact post a Story would get (text, UTM link, weight, every check) without sending or recording anything. One model call.",
     "STORY_LINEAGE [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements pause", "Pause announcements: nothing posts, eligible Stories wait as Blocked: paused.", "[--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements resume", "Resume announcements and announce the Stories that waited.", "[--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements settings show", "Show mode, the rules (numbered, each with its Story types, sections, bar and when it took effect), account, budget, prices and the pause.", "[--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements settings set", "Change announcement settings (a person only; admins save). Add, change and remove rules by number; every rule is checked and every problem listed; --dry-run shows the settings as they would be.",
     "[--mode off|dry_run|on] [--remove-rule N ...] [--require-reviewed-source | --no-require-reviewed-source] [--budget TEXT] [--billing-cycle-day N] [--label-confirmed | --no-label-confirmed] "
     "[--rules-file PATH] [--add-rule [types=VALUE] [sections=VALUE] [min-stars=VALUE]] [--change-rule N [types=VALUE] [sections=VALUE] [min-stars=VALUE]] [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements settings check", "Check a settings change and show the settings as they would be, saving nothing: what `settings set --dry-run` runs.",
     "[--mode off|dry_run|on] [--remove-rule N ...] [--require-reviewed-source | --no-require-reviewed-source] [--budget TEXT] [--billing-cycle-day N] [--label-confirmed | --no-label-confirmed] "
     "[--rules-file PATH] [--add-rule [types=VALUE] [sections=VALUE] [min-stars=VALUE]] [--change-rule N [types=VALUE] [sections=VALUE] [min-stars=VALUE]] [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements account status", "Show mode, pause, the cycle's spend against the budget and the connected account.", "[--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements account connect", "Print the newsroom page where the X account is connected. Connecting is a browser step; nothing is connected from here.", "[--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements account set-app", "Save the X app's client ID and secret together (a person only; admins save). At a terminal it asks for the ID and the hidden secret; otherwise the secret is read from PAPYRUS_X_CLIENT_SECRET or standard input, never a flag.",
     "[--client-id ID] [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements hashtags", "List the hashtags a Story's announcement may use: its accepted tagged concepts, most-used first.", "STORY [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements blocked", "List the Stories that qualified for X and are waiting, each with its reason.", "[--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements retry", "Try a failed Delivery again: back to ready, and the next try is the next attempt. A person only.", "DELIVERY_ID [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements review show", "Show the publication's announcement review and each override, and what a channel and kind would get.", "[--channel TEXT] [--kind TEXT] [--list TEXT] [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements review set", "Set the announcement review for the publication, or for one channel, kind or list. Applies to Announcements made afterwards.", "--approval none|soft|hard|inherit [--channel TEXT] [--kind TEXT] [--list TEXT] --reason TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements delivery review", "Change the review of one Delivery that has not gone. The publication's policy and the other Deliveries do not change.", "DELIVERY_ID --approval none|soft|hard [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements draft", "Save a Delivery's words as the next version, or keep a text or picture beside the draft as a candidate.",
     "DELIVERY_ID [--replaces N] [--text TEXT] [--image-key TEXT] [--candidate | --no-candidate] [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements candidate choose", "Choose one candidate as the Delivery's words: a new version. The other candidates are kept.",
     "DELIVERY_ID CANDIDATE --replaces N [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements versions", "List a Delivery's versions and candidates: who saved each, when, what it replaced and which blocks are pinned. With a version or a candidate, its words.",
     "DELIVERY_ID [--version N] [--candidate TEXT] [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements preview", "Show a Delivery's words (or words you have not saved) the way their channel will show them, with the checks that apply to that channel.",
     "DELIVERY_ID [--version N] [--text TEXT] [--language TEXT] [--input-file PATH]", "editor", "reads", "announcements"),
  _e("announcements pinned", "Change or unpin a block a person pinned, as the next version.",
     "DELIVERY_ID --replaces N --block N [--text TEXT] [--unpin | --no-unpin] [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements release", "Release a Delivery: hand it to its channel now.", "DELIVERY_ID [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements unlock", "Unlock a Delivery after its lock time, so it can be edited again.",
     "DELIVERY_ID [--lock-at TEXT] [--release-at TEXT] [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements example", "Say how far what a person changed in an announcement should reach, so later drafts can follow it. With no scope the edit stays a candidate that changes nothing. A person only.",
     "DELIVERY_ID [--scope this_one|channel|kind|publication] [--reason TEXT] [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements preferred", "Save how a Delivery that went out should have read, as a preferred version that is never sent. It teaches and changes no public text. A person only.",
     "DELIVERY_ID --replaces N --text TEXT [--scope this_one|channel|kind|publication] [--reason TEXT] [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements correct", "Correct a Delivery that went with a new public text: the next generation, which supersedes the one that went. The text is checked like a new Delivery's.",
     "DELIVERY_ID --text TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements record-manual", "Record the address of a post a person made by hand for a manual Delivery: the Delivery becomes sent and its attempt names the signed-in person. A person only.",
     "DELIVERY_ID --url URL [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  _e("announcements withdraw", "Withdraw a Delivery: stop one that has not gone, or take back one that went where the channel can (a post on X is deleted).", "DELIVERY_ID [--input-file PATH] [--dry-run]", "editor", _DRY, "announcements"),
  # ---- ratings (the operation table is the source of the flags; a test keeps these in step) -----------------------------------------------
  _e("ratings set", "Give a Story a star rating, 1 to 5, as the editor's value. Only a person rates; an agent suggests with ratings suggest.",
     "STORY_LINEAGE --stars N [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  _e("ratings suggest", "Suggest stars for a Story nobody has rated: 3 or 4, or 5 for a five-star candidate. It sits beside the rating and is never the rating.",
     "STORY_LINEAGE --stars N [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  _e("ratings confirm", "Make a Story's suggested stars your rating, or give other stars instead.",
     "STORY_LINEAGE [--stars N] [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  _e("ratings suggestions-review", "Raise the day's one review of suggested ratings, or add Stories to it while it is open.",
     "--day TEXT --suggestions JSON [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  # ---- handoffs (the operation table is the source of the flags; a test keeps these in step) ----------------------------------------------
  _e("handoffs request", "Ask another responsibility for one piece of work on a Story: an Assignment that says who asked and why, and wakes the responsible agent once.",
     "STORY_LINEAGE --responsibility TEXT --why TEXT [--input-file PATH] [--dry-run]", "editor", _DRY, ""),
  # ---- figures (render reads the site's design system and writes local files only) -------------------------------------
  _e("figures render", "Check a figure and render its light and dark pictures (always both) with the site's design system. Needs Playwright and Chromium or Chrome.",
     "FOLDER... [--design-system DIR | --neutral-default] [--out DIR] [--check-only] [--json]  "
     "(FOLDER holds figure.svg and figure.json; with neither flag it reads the design system the signed-in site stores, `design-system show`, and stops when there is none; "
     "--design-system DIR overrides it with a folder; --neutral-default is the unbranded default for a site with no design system: say so; "
     "writes SLUG.png, SLUG.dark.png and SLUG.figure.json next to the figure, or into --out for one figure; --check-only writes nothing; exits 1 when any figure has a problem)",
     "both", "local", "figures"),
  _e("figures directive", "Print the ::image{} line for a figure's Story, from its figure.json.", "FOLDER", "both", "reads", "figures"),
  _e("figures rules", "Print the figure rules of the signed-in site (its own text when it saved figure rules with papyrus guidelines save --kind figure-rules, otherwise the general rules, where light and dark are both mandatory); --packaged prints the general rules only.", "[--packaged]", "both", "reads", "figures"),
  _e("figures primitives", "Print the shape library (glyphs, arrowhead, patterns) every figure can use.", "", "both", "reads", "figures"),
  _e("figures localize", "Optional: make a language variant of a figure. Translates only the figure's <text> content, alt text and caption into the language (the Story's glossary, register notes and Humanus checks, which advise and never block), renders light and dark pictures with the usual figure checks, and with --save stores them as the translation's variant. A figure with no variant keeps showing the original with its alt text and caption translated.",
     "FOLDER --story STORY --language LANGUAGE [--design-system DIR | --neutral-default] [--out DIR] [--check-only] [--json] [--save --reason TEXT [--original STORED_PATH] [--author-label NAME] [--dry-run]]  "
     "(writes the folder SLUG-LANGUAGE next to FOLDER and its pictures; reads the Story and its translation, writes only the translation STORY--LANGUAGE and only with --save)",
     "both", _DRY, "figures"),
  _e("figures variant", "The manual path to a language variant of any picture, a raster image included: the files you give become the translation's picture in place of the original, linked to it.",
     "--story STORY --language LANGUAGE --original STORED_PATH --light FILE [--dark FILE] [--alt TEXT] [--caption TEXT] --reason TEXT [--author-label NAME] [--dry-run]  "
     "(STORED_PATH is the src of the picture on the original Story; a figure with no --dark picture is refused where the site requires dark figures; writes only STORY--LANGUAGE)",
     "both", _DRY, "figures"),
  # ---- design-system (the site's tokens, fonts, mapping and worked examples, kept in the backend) ----------------------
  _e("design-system show", "Show the design system the signed-in site stores: its version, roles, fonts, worked examples and figure settings (or that it has none).",
     "[--version N] [--json]", "both", "reads", "figures"),
  _e("design-system pull", "Write the stored design system into a folder, exactly as it was pushed (text verbatim, fonts as files, settings.json when set).",
     "DIR [--version N] [--force]  (DIR must be new or empty unless --force; the folder works as `figures render --design-system DIR`)", "both", "local", "figures"),
  _e("design-system push", "Publish a design system folder as the site's next design system version (a site repository does this at deploy). Checks it first; an unchanged folder makes no version.",
     "DIR --reason TEXT [--author-label NAME] [--dry-run]  (DIR holds mapping.json, its tokens file, the fonts it names, examples/NAME/figure.svg + figure.json, and an optional "
     "settings.json such as {\"requireDarkFigures\": true}; a folder with no settings.json keeps the site's settings; signed in the author is the person; "
     "--author-label is required on the operator lane)", "both", _DRY, "figures"),
])

_ENTRIES.update(dict([
  # ---- ideas (the full text is `ideas.commands.USAGE`) ------------------------------------------------------------
  _e("ideas digest", "Digest recent References by section and Cyclotron label (not by concept cluster or link); writes a local file.",
     "--publication KEY [--since 7d] [--status accepted[,pending]] [--max-references N] [--excerpts] [--out DIR] [--json]", "both", "local", "ideas"),
  _e("ideas synthesize", "Synthesize private story ideas from a digest and file them at the idea stage. Needs a model key (OPENAI_API_KEY).",
     "--publication KEY [--digest ID|PATH | --since 7d [--status ...] [--excerpts]] [--max 5] [--store items|json] [--feedback FILE] [--model NAME] [--dedupe-threshold X] "
     "[--max-cost-usd 0.50] [--story-days N] [--out DIR] [--report FILE] [--json]  (--store json keeps the ideas as local files only)", "both", "writes", "ideas"),
  _e("ideas trends", "File ideas from a weekly knowledge snapshot's trends. Needs a model key.",
     "--site KEY --snapshot PATH|URL [--store items|json] [--dry-run] [--max 3] [--trend-config FILE] [--model NAME] [--dedupe-threshold X] [--max-cost-usd 0.50] "
     "[--story-days N] [--exclude-host HOST ...] [--out DIR] [--report FILE] [--json]", "both", _DRY, "ideas"),
  _e("ideas monitor-stories", "File a cited story idea for accepted, monitored References that have none. Needs a model key.",
     "--site KEY [--corpus-key KEY] [--limit 3] [--since 7d] [--status accepted[,pending]] [--store items|json] [--dry-run] [--model NAME] [--dedupe-threshold X] "
     "[--max-cost-usd 0.50] [--story-days N] [--exclude-host HOST ...] [--out DIR] [--report FILE] [--json] [--packs-only | --single-only]", "both", _DRY, "ideas"),
  _e("ideas migrate-proposals", "Move open story_draft Proposals to Items at the idea stage; a dry run unless --write (needs an editor session).",
     "[--write] [--json]", "editor", "reads", ""),
  _e("ideas labels", "Editors' accept and decline decisions on generated ideas as JSON Lines for a Cyclotron (read only).", "[--out FILE]", "both", "reads", ""),
  _e("ideas select", "Select Stories for a feed or page by the site's signals.", "[options]  (see `docs/idea-pipeline.md`)", "unverified", "unknown", ""),
  # ---- ops content: the rest (the text is in `papyrus_content.cli.print_usage`) ---------------------------------------
  _e("ops content project", "Project the site's pages from the content store (all pages, listings, item pages, one item, or reconcile).",
     "(--all | --listings | --item-pages | --reconcile [--dry-run] [--only SITE_RELATIVE_PREFIX] [--amplify-outputs PATH] | --item ITEM_ID [--unpublished] | --unpublished-items FILE) "
     "[--from-dir CONTENT_DIR] [--out DIR] [--static-dir DIR] [--knowledge-dir DIR] [--allow-deletions] [--bucket B] [--json]  (--dry-run exists only with --reconcile)",
     "operator", "writes", "publish"),
  _e("ops content renditions", "Create image renditions (sizes) for stored pictures. Signed in with no --function-name it needs no AWS login.",
     "(--backfill | --source SRC_PATH) [--dry-run] [--media-bucket B] [--function-name F] [--workers N] [--json]", "both", _DRY, ""),
  _e("ops content export-published", "Export published items as Markus files.", "--out DIR [--tenant ID] [--drafts] [--clean] [--allow-empty] [--bucket B] [--auth guest] [--json]", "operator", "local", ""),
  _e("ops content upload-preview", "Upload a built preview folder to the preview bucket.", "--dir DIR [--bucket B] [--prefix preview/] [--json]", "operator", "writes", ""),
  _e("ops content markus-derive", "Derive the Markus intermediate form of a Markdown file.", "(--file article.md | --stdin) [--emit-ir]", "both", "reads", ""),
  _e("ops content import-markus", "Import Markus files as items.",
     "--content-dir DIR [--article-dirs a,b] [--draft-dirs drafts=articles] [--aliases-file F] [--image-source-dir D] [--bucket B] [--tenant ID] [--no-publish] [--force] [--dry-run] [--rebuild-app-id ID] [--json]",
     "operator", _DRY, ""),
  _e("ops content convert-bodies", "Convert stored bodies to the current format.", "[--models Item,PublishedItem] [--dry-run | --apply] [--json]  (a dry run unless --apply)", "operator", "unknown", ""),
  _e("ops content adopt-tenant-data", "Adopt pre-tenant rows into a tenant; a dry run unless --apply.", "--tenant ID [--apply] [--json]", "operator", "unknown", ""),
  _e("ops content backfill-tenant-id", "Stamp tenantId on rows written without one; a dry run unless --apply.", "--tenant ID [--models A,B] [--apply] [--json]", "operator", "unknown", ""),
  _e("ops content schema-check", "Check that a GraphQL type has the named fields.", "[--type NAME] [--fields a,b]", "operator", "reads", ""),
]))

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
  "references": ["search", "list", "show", "text", "make-catalog", "create-from-catalog", "link-concept", "link", "set-stars", "check-links", "approve", "reject", "suggest-links"],
  "stories": ["list", "show", "create", "save-version", "move", "set-slug", "retire", "schedule", "schedule-list", "schedule-suggest", "set-stars", "link-concept", "link-story", "link-reference", "suggest-links",
              "check-links", "lens-check", "measure", "next", "step", "versions", "note", "agent-note"],
  "pod": ["init", "id", "check", "build", "load"],
  "account": ["plan", "up", "render"],
  "agents": ["validate", "apply", "schedules", "listeners", "set-rung", "set-budget", "evidence"],
  "knowledge": ["concepts", "entities", "query"],
  "knowledge concepts": ["search", "related"],
  "knowledge entities": ["list", "link"],
  "ops": ["content", "relations", "corpora"],
  "ops content": ["publish", "update-live", "rerender", "refresh", "inspect-page", "unpublish"],
}


GROUP_SUMMARIES = {
  "knowledge concepts": "Find concepts by meaning and see the concepts near one (search, related); operator imports.",
  "knowledge entities": "List, link and review concepts (generated entities).",
  "knowledge clusters": "Review topic clusters (operator).",
  "knowledge relations": "Review typed relations between concepts (operator).",
  "knowledge topics": "Category and topic steering (operator).",
  "knowledge ontology": "Ontology maintenance (operator).",
  "knowledge wiki": "Public wiki pages: sync and publish (operator).",
  "knowledge run": "Undo or restore a knowledge run (operator).",
  "knowledge corpus": "Export the published items of a site as a Biblicus-ready folder.",
  "ops content": "Publish, re-render and refresh pages, and content maintenance.",
  "ops relations": "The relation-type vocabulary (operator).",
  "ops corpora": "Corpus status and sync (operator).",
  "ops categories": "Category steering (operator).",
  "ops messages": "Message maintenance (operator).",
  "ops site": "Site copy (operator).",
  "ops": "Content, relations, corpora, categories, messages and site operations.",
}
GROUP_SUMMARIES["account"] = "A customer's AWS account as one checked-in definition: plan and up read the live account and report no changes or the drift; render writes the deployer's config from it."
GROUP_SUMMARIES["pod"] = "A folder of Markdown notes as a pod: init, id, check, build and load. Only load signs in to a site."
GROUP_SUMMARIES["agents"] = "Agent definition files, one per always-on agent: validate a folder of them offline, apply them to a site as its deploy does, keep the site's schedule group and listener index in step with them, and set an agent's rung in the site's policy."
GROUP_SUMMARIES["guidelines"] = "Writing, image and video guidelines for the site or a section: read, resolve, diff, save and history, and check files against guideline files offline."
GROUP_SUMMARIES["design-system"] = "The site's design system for figures (tokens, fonts, mapping, worked examples, figure settings), kept in the backend: show, pull, push."
GROUP_SUMMARIES["announcements"] = "Announce Stories on the publication's X account once, automatically: dry runs, audit trail, budget and pause. Posting goes through Caducus."
GROUP_SUMMARIES["ratings"] = "Rate a Story: a person gives 1 to 5 stars; an agent only suggests stars beside the rating, and a person confirms, changes or ignores them."
GROUP_SUMMARIES["handoffs"] = "Ask another responsibility for work on a Story: an Assignment that names who asked and why, and wakes the responsible agent once."
GROUP_SUMMARIES["figures"] = "Diagrams, charts and illustrations: render a figure to a light and a dark picture and check it."


def _legacy(path: list[str]) -> Usage | None:
  from .group_commands import COMMAND_USAGE

  if len(path) < 2:
    return None
  text = COMMAND_USAGE.get((path[-2], path[-1]))
  if path[:2] == ["knowledge", "concepts"] and len(path) == 3:
    text = text or COMMAND_USAGE.get(("relations", path[2]))
  if not text:
    return None
  return Usage(" ".join(path), "", text, "unverified", "unknown")


def _registered(key: str) -> Usage | None:
  from papyrus_content.command_registry import GENERATED_CLI_COMMANDS
  from papyrus_content.registered_commands import usage_line

  for command in GENERATED_CLI_COMMANDS:
    if f"{command.group} {command.command}" == key:
      return Usage(key, command.description, usage_line(command), "both", command.writes)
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
  if path[:2] == ["knowledge", "concepts"] and len(path) == 3:
    alias = _ENTRIES.get(f"ops relations {path[2]}")
    if alias is not None:
      return Usage(key, alias.summary, alias.usage, alias.lane, alias.writes, alias.guide)
  return _drafted(key)


def summary_for_path(path: list[str]) -> str:
  if " ".join(path) in GROUP_SUMMARIES:
    return GROUP_SUMMARIES[" ".join(path)]
  if path and path[0] == "images":
    from papyrus_content.images.cli import COMMANDS

    for found in COMMANDS:
      if found["words"] == path[1:]:
        return found["summary"]
    return ""
  entry = usage_for_path(path)
  return entry.one_line() if entry is not None and entry.summary else ""


def has_documented_usage(path: list[str]) -> bool:
  entry = usage_for_path(path)
  return entry is not None and not entry.usage.startswith("[options]  (this command's flags are not documented yet")
