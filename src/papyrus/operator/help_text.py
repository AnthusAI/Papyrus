from __future__ import annotations

import argparse

VERSION = "0.1.0"

TOP_LEVEL_HELP = """\
Usage: papyrus [--help] [--version] [--site SITE] [--auth iam] [--backend local|cloud] <group> <command> [options]

Agents: run `papyrus guide` (or `papyrus guide --list`) for task-first recipes with exact syntax. Every command has `--help`.

Operator groups:
  guide         Print the agent CLI guide (papyrus guide --list; papyrus guide TASK)
  references    List or show references (local pod or cloud GraphQL); search them by words and meaning (signed in)
  monitors      Monitoring state (overview, page; signed in, read-only) and Hacker News worker checkpoints
  assignments   List newsroom assignments (cloud) or pod stories (local)
  knowledge     Knowledge query and steering utilities
  reporting     Reporting assignment workflow
  research      Research assignment workflow
  sections      Newsroom section maintenance
  editions      Edition planning
  procedures    Tactus and policy commands
  automations   Automation records: list, show, runs, run (now), create, update, attention, acknowledge
  reviews       Human review points: list, show, raise, answer, withdraw, wait, steering, recipients
  analysis      Analysis and reindex tooling
  ops           Content, corpora, categories, messages, and site copy
  videos        Video pipeline commands
  reader        Reader steering exports (reader feedback export)
  proposals     File, decide and publish map proposals (proposals create|list|show|transition|approve|decline|override|pin|hold|exclude-votes|needs-a-look|publish)
  ideas         Digest recent references and synthesise private story ideas (ideas digest|synthesize)
  items         Stories as a whole (items link-references)
  home-page     Public data of the home page (home-page snapshot)
  images        Pictures for Stories: stock search, generation, review, apply and undo (images <command>)
  agents        Agent definition files, one per always-on agent (agents validate offline; agents apply and agents schedules to a site; agents set-rung sets an agent's rung; agents set-budget sets the AI budget and releases waiting wakes; agents pause|resume|pauses|wake are the poke-in operations)
  guidelines    Writing, image and video guidelines for the site or a section (guidelines show|resolve|diff|save|history|check)
  announcements Announce Stories on the publication's X account: one Announcement and one Delivery for each channel, dry runs, withdraw, budget and pause (announcements where|recent|explain|dry-run|pause|resume|withdraw|settings|account)
  handoffs      Ask another responsibility for work on a Story: an Assignment that names who asked and why (handoffs request)
  ratings       Rate a Story: a person gives 1 to 5 stars; an agent suggests and a person confirms (ratings set, suggest, confirm)
  figures       Diagrams, charts and illustrations: render a figure to a light and a dark picture and check it (figures render|directive|rules|primitives|localize|variant)
  pod           A folder of Markdown notes as a pod: start one, mint ids, check it (pod init|id|check; files only, no sign-in)
  account       A customer's AWS account as one checked-in definition: read it against the live account (account plan|up|render; plan and up only read)
  design-system The site's design system for figures, kept in the backend (design-system show|pull|push)
  editorial     Editorial context and quality loop commands
  publication   Create the backend's canonical publication (publication init)
  site          Site repository operations (site google-secrets set|check)
  batch         Batch registration and enrichment
  links         Console addresses of a Story, Reference, Concept, Assignment or review item (links --story|--reference|--concept|--assignment|--review)
  login         Google newsroom sign-in using a configured native OAuth client
  logout        Remove the local user session and attempt provider revocation
  whoami        Renew and identify the selected newsroom user
  auth status   Inspect the selected user session without opening a browser

Signing in (which lane a command calls the site with):
  Signed in (the default): `papyrus login SITE` once, then every command runs as you. With no session a command refuses.
  --site SITE   Choose one of your signed-in sites for this command (or PAPYRUS_SITE).
  --auth iam    The operator lane: this process's own AWS credentials. Never chosen by itself; a worker, deploy or CI step that
                runs as its own AWS role declares it (or sets PAPYRUS_GRAPHQL_AUTH=iam).
  A CLI newer than the site's backend refuses what that backend cannot do; upgrade the site rather than switching lanes.

Backend selection:
  Use --backend local|cloud, PAPYRUS_BACKEND, or .papyrus/operator-cli.config.yaml.
  When unset, cloud is selected when GraphQL env is present; otherwise local pod path.
"""


def build_references_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(prog="papyrus references", add_help=False)
  subparsers = parser.add_subparsers(dest="command")

  list_parser = subparsers.add_parser("list", help="List references for the active backend")
  list_parser.add_argument("--limit", type=int, default=25)
  list_parser.add_argument("--status", default="")
  list_parser.add_argument("--order", default="newest")
  list_parser.add_argument("--corpus-key", default="")
  list_parser.add_argument("--backend", choices=["local", "cloud"], default="")

  show_parser = subparsers.add_parser("show", help="Show one reference")
  show_parser.add_argument("reference_id")
  show_parser.add_argument("--backend", choices=["local", "cloud"], default="")

  search_parser = subparsers.add_parser("search", help="Find References by words and meaning, rated or not (signed in, read-only)")
  search_parser.add_argument("query", nargs="+")
  search_parser.add_argument("--site", default="")
  search_parser.add_argument("--show", choices=["unrated", "rated", "all"], default="all")
  search_parser.add_argument("--limit", type=int, default=24)
  search_parser.add_argument("--cursor", default="")
  search_parser.add_argument("--json", action="store_true")

  register_parser = subparsers.add_parser("register", help="Register a local pod reference artifact")
  register_parser.add_argument("--url", required=False, default="")
  register_parser.add_argument("--title", required=False, default="")
  register_parser.add_argument("--status", default="pending")
  register_parser.add_argument("--why", default="")
  register_parser.add_argument("--story", default="", help="Kanbus story id (or use local.defaultStory in config)")
  register_parser.add_argument("--corpus-key", default="")
  register_parser.add_argument("--id", default="", help="Optional stable reference id")
  register_parser.add_argument("--backend", choices=["local", "cloud"], default="local")

  return parser


def build_assignments_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(prog="papyrus assignments", add_help=False)
  subparsers = parser.add_subparsers(dest="command")

  list_parser = subparsers.add_parser("list", help="List cloud Assignments or local pod stories")
  list_parser.add_argument("--limit", type=int, default=25)
  list_parser.add_argument("--status", default="")
  list_parser.add_argument("--type", default="")
  list_parser.add_argument("--backend", choices=["local", "cloud"], default="")

  return parser


def build_knowledge_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(prog="papyrus knowledge", add_help=False)
  subparsers = parser.add_subparsers(dest="command")
  subparsers.add_parser("query", help="Run knowledge query")
  subparsers.add_parser("vector-index", help="Vector index maintenance")
  subparsers.add_parser("signals", help="Signal reports")
  ontology = subparsers.add_parser("ontology", help="Ontology utilities")
  ontology.add_argument("ontology_command")
  topics = subparsers.add_parser("topics", help="Category/topic steering")
  topics.add_argument("topics_command")
  concepts = subparsers.add_parser("concepts", help="Semantic relation concepts")
  concepts.add_argument("concepts_command")
  corpus = subparsers.add_parser("corpus", help="Export the published items of a site as a Biblicus-ready folder: export --out DIR")
  corpus.add_argument("corpus_command")
  subparsers.add_parser("publish-run", help="Import a workstation run (clusters, entities, front-matter entities); dry run unless --apply")
  subparsers.add_parser("snapshot", help="Write the public knowledge JSON (_data/knowledge/) for a site")
  subparsers.add_parser("archive", help="Archive the week's snapshot under _data/knowledge/history/ (same options as snapshot)")
  subparsers.add_parser("cloud-run", help="One stage of the scheduled cloud knowledge run: --stage NAME (the container command; see docs/knowledge-cloud-run.md)")
  subparsers.add_parser("topic-config", help="Write the BERTopic configuration with the stop-word vectorizer: --out FILE [--stop-words FILE]")
  subparsers.add_parser("extract-entities", help="Find the entities in a corpus's extracted texts with Jev: --corpus DIR --extraction-snapshot EXTRACTOR:ID --vocabulary FILE --registry FILE --out DIR")
  entities = subparsers.add_parser("entities", help="Review entities (--actor ai|human required): list, accept, reject, rename, describe, retype, registry")
  entities.add_argument("entities_command")
  clusters = subparsers.add_parser("clusters", help="Review topic clusters (--actor ai|human required): list, accept, name, reject")
  clusters.add_argument("clusters_command")
  relations = subparsers.add_parser("relations", help="Review typed relations between entities (--actor ai|human required): list, accept, reject")
  relations.add_argument("relations_command")
  wiki = subparsers.add_parser("wiki", help="Public wiki pages: sync accepted entities and topics into drafts, publish with a review stamp")
  wiki.add_argument("wiki_command")
  return parser


def build_editorial_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(prog="papyrus editorial", add_help=False)
  subparsers = parser.add_subparsers(dest="command")
  context = subparsers.add_parser("context", help="Resolve current editorial guidance with source provenance")
  context.add_argument("--section")
  context.add_argument("--story")
  context.add_argument("--assignment")
  context.add_argument("--format", choices=["json", "text"], default="json")
  context.add_argument("--max-characters", type=int, default=0)
  check = subparsers.add_parser("check", help="Check a draft against the site's editorial policies (Humanus)")
  check.add_argument("--draft", required=True, help="Markus/Markdown body to check (read-only).")
  check.add_argument("--story", help="The story (lineage id or slug) this draft revises, so its own saved versions are not compared as other stories by the cross-story boilerplate check.")
  check.add_argument("--section", help="Desk key, for desk policies.")
  check.add_argument("--language", help="Language of the draft (en, es-419, zh-Hans ...). Default: the site's primary language.")
  check.add_argument("--pack", help="Use this Humanus policy-pack file instead of the site's policies.")
  check.add_argument("--output")
  suggest = subparsers.add_parser("suggest", help="Rewrite options for one finding or a passage; never edits the draft")
  suggest.add_argument("--draft", required=True)
  suggest.add_argument("--finding-id")
  suggest.add_argument("--select")
  suggest.add_argument("--note")
  suggest.add_argument("--story", help="The story this draft revises (lineage id or slug); see `editorial check --story`.")
  suggest.add_argument("--section")
  suggest.add_argument("--language", help="Language of the draft. Default: the site's primary language.")
  subparsers.add_parser("pack", help="Print the site's effective policy pack for a desk")
  subparsers.add_parser("import", help="Add a style profile's controls as editorial policies")
  subparsers.add_parser("policies", help="List policies, import a starter pack, ensure the default packs, add policies from a policy-pack file (add), or export them (export)")
  languages = subparsers.add_parser("languages", help="Show how the site serves its languages, enable or disable a language, or set which are public, their URL prefixes and slug policies")
  languages.add_argument("--enable", help="Comma-separated languages (es-419, zh-Hans) the site starts writing in: enabled, never public, with their starter policy packs imported.")
  languages.add_argument("--disable", help="Comma-separated languages the site stops writing in. Refused for the primary language and for a language that has translations.")
  languages.add_argument("--set-public", help="Comma-separated languages the public site serves besides the primary.")
  languages.add_argument("--set-prefix", action="append", help="TAG=PREFIX: the URL prefix of one language.")
  languages.add_argument("--set-slug", action="append", help="TAG=POLICY: translated, characters, pinyin or primary.")
  languages.add_argument("--set-segment", action="append", help="TAG:SEGMENT=TRANSLATED: the path segment of a section, type or page in one language.")
  languages.add_argument("--auto", choices=("on", "off"), help="Translate every Story into every enabled language when it is published.")
  languages.add_argument("--auto-automation", help="The Automation that runs the translation procedure.")
  languages.add_argument("--auto-publish", choices=("on", "off"), help="Publish the translations a run saved cleanly.")
  languages.add_argument("--dry-run", action="store_true")
  languages.add_argument("--json", action="store_true")
  version = subparsers.add_parser("check-version", help="Check one saved version and store the result with it")
  version.add_argument("--item", required=True)
  version.add_argument("--json", action="store_true")
  drafts = subparsers.add_parser("check-drafts", help="Check every unpublished draft version not yet checked")
  drafts.add_argument("--limit", type=int)
  drafts.add_argument("--dry-run", action="store_true")
  return parser


def print_group_help(group: str) -> None:
  """`papyrus <group>`: every command of the group with a one-line description (from the usage table), the useful ones first."""
  from papyrus.operator.help_dispatch import group_text, route_tree

  node = route_tree().get(group)
  if node is None:
    print(TOP_LEVEL_HELP)
    return
  print(group_text([group], node))
  if group == "assignments":
    print("\nCloud rows are GraphQL Assignment work records (kind: newsroom-assignment).")
    print("Local rows are Kanbus pod stories (kind: pod-story).")
    print("Use kbs for board columns, transitions, and workflow state.")
  if group == "references":
    print("\nFiling and linking References as an agent: `papyrus guide find`, `papyrus guide file-reference`, `papyrus guide tag-and-link`.")
    print("`register` is for the local pod only; it does not file a Reference on a site.")
