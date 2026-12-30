"""The ``papyrus knowledge`` commands."""
from ._text import tolerant
from ..command_registry import CLI_ANY, Group, Positional, Verb, OPERATOR_WRITE, RID, QUERY, PAGE_HELP
from ._wrapped import wrapped
from ..knowledge_snapshot.parallel import MAXIMUM_WORKERS

GROUP = Group("knowledge", "Knowledge & Distribution", "Concepts, sections, doctrine and relations.", ("Discover", "Curate", "Structure", "Operate"),
              {"proposals": "Concepts, topic clusters and relations waiting for a decision.", "concepts": "Concepts that tag Stories and References.",
               "sections": "The site's sections.", "relations": "Relations between Concepts.",
               "doctrine": "The publication's mission and policy.",
               # --- knowledge operator commands (legacy-routes slice) ---
               "runs": "The knowledge run: its cloud stages, results and undo.", "snapshot": "The public knowledge files of a site.",
               "corpus": "The site's published items as a corpus, and the knowledge index.", "ontology": "Ontology maintenance.",
               "topics": "Topic and category steering.", "signals": "Signal and trend reports.", "wiki": "The public wiki pages.", "related": "The Concepts near a Concept."},
              # --- end knowledge operator commands ---
              cli_migrated=True)

def _options(text: str = "", switch: str = "", whole: str = "", positive: str = "", number: str = "", repeated: str = "", **special: dict) -> dict:
    """The flags of a wrapped verb, keyed by flag spelling with a JSON-schema rule each: ``text``, ``switch`` (takes no value), ``whole`` (an integer), ``positive`` (an
    integer of at least 1), ``number`` and ``repeated`` (text that may be given again) name the flags of that kind, and ``special`` gives a flag its own rule."""
    options: dict[str, dict] = {}
    for kind, names in (({"type": "string"}, text), ({"type": "boolean"}, switch), ({"type": "integer"}, whole), ({"type": "integer", "minimum": 1}, positive),
                        ({"type": "number"}, number), ({"type": "string", "repeatable": True}, repeated)):
        options.update({name: dict(kind) for name in names.split()})
    options.update({name.replace("_", "-"): rule for name, rule in special.items()})
    return options


def _choice(*values: str) -> dict:
    return {"type": "string", "enum": list(values)}


WORKERS = {"type": "integer", "minimum": 1, "maximum": MAXIMUM_WORKERS}
ACTOR_NAMES = "actor actor-name"
SNAPSHOT_TEXT = ("records out site-bucket bucket static-dir amplify-outputs from-dir reference-documents monitor-records beats-config beats-category-set beat-href as-of "
                 "entity-href cluster-href maker-kind concept-kinds public-kinds vocabulary types")
SNAPSHOT_SPECIAL = {"parallel": WORKERS, "unaccepted_clusters": _choice("hide", "unnamed")}
ONTOLOGY_CONCEPTS = "concept-id concept"
ONTOLOGY_RELATIONS = "relation-id relation concept-id concept"
STEERING_FILES = "config lexical-config"

REVISION_FLAG = {"expectedRevision": "revision"}
CONCEPT = Positional("concept", "concept")
ID_HELP = "Name a proposal as concept:<node key>, relation:<relation id> or cluster:<proposal id>, as proposals list prints it."
REVISION_HELP = "--revision is the revision that proposals show (or concepts show) printed; a changed row is refused as a stale revision, so read it again and retry."
ACTOR_HELP = "--actor says who decided: ai or human. An agent's decision is always recorded as ai; a person's defaults to human."

VERBS: tuple[Verb, ...] = (
    # --- knowledge proposals (PPY-08bb30) ---
    Verb("knowledge:proposals-list", "knowledge", "list", "Discover", "List Concepts, topic clusters or relations waiting for a decision.",
         f"List proposals of one kind: --kind concept (the default), cluster or relation, with --status proposed (the default), accepted, rejected or all. Each row has an id to give to proposals show, approve or reject, and its revision. "
         f"Concepts come with the best candidates first. A relation proposal needs --concept (the Concept whose relations to list); the command line also takes --all for every Concept's relations. "
         f"--import-run narrows Concept proposals to one import run. {PAGE_HELP}",
         ("papyrus knowledge proposals list", "papyrus knowledge proposals list --kind cluster", "papyrus knowledge proposals list --kind relation --concept city-council"),
         sub_noun="proposals", cli_flags={"all": "all"}),
    Verb("knowledge:proposals-show", "knowledge", "show", "Discover", "Read one proposal with the evidence for it.",
         f"Read a proposal and the evidence a decision needs. A Concept shows how many mentions are confirmed and unconfirmed and up to 20 Stories and References that mention it; a relation shows both Concepts and the explanation; "
         f"a topic cluster shows its top terms and size. The revision it prints is what approve and reject must quote. {ID_HELP}",
         ("papyrus knowledge proposals show concept:person--ada-lovelace",), sub_noun="proposals", positionals=(RID,)),
    Verb("knowledge:proposals-approve", "knowledge", "approve", "Curate", "Approve a proposal.",
         f"Approve a Concept (it is adopted, and the mentions found for it are confirmed), a relation (it is confirmed) or a topic cluster (--name gives the cluster its name). {REVISION_HELP} {ACTOR_HELP} {ID_HELP}",
         ("papyrus knowledge proposals approve concept:person--ada-lovelace --revision 2026-12-07T10:00:00Z", 'papyrus knowledge proposals approve cluster:cluster-1 --revision 2026-12-07T10:00:00Z --name "School funding"'),
         sub_noun="proposals", positionals=(RID,), flags=REVISION_FLAG),
    Verb("knowledge:proposals-reject", "knowledge", "reject", "Curate", "Reject a proposal, with a reason.",
         f"Reject a Concept, a relation or a topic cluster. --reason says why, in at most 500 characters and with no email address; it is kept with the decision. {REVISION_HELP} {ACTOR_HELP} {ID_HELP}",
         ('papyrus knowledge proposals reject concept:person--ada-lovelace --revision 2026-12-07T10:00:00Z --reason "Not a person the site covers"',),
         sub_noun="proposals", positionals=(RID,), flags=REVISION_FLAG),
    # --- knowledge concepts ---
    Verb("knowledge:concepts-search", "knowledge", "search", "Discover", "Find Concepts by a phrase, or list them all.",
         "Find accepted Concepts matching the phrase: a name or alias match comes first, then (where the site has a concept index) the nearest by meaning. Each hit says whether it has a public page, how many Stories and References carry it, and whether it may duplicate another. "
         "A Concept is a named topic, person or organisation that Stories and References are tagged with. --list lists every accepted Concept alphabetically instead. --limit sets how many hits (default 10).",
         ('papyrus knowledge concepts search "city council"', "papyrus knowledge concepts search --list"), sub_noun="concepts", positionals=(QUERY,)),
    Verb("knowledge:concepts-show", "knowledge", "show", "Discover", "Read one Concept.",
         "Read a Concept by its id.", ("papyrus knowledge concepts show concept-42",), sub_noun="concepts", positionals=(RID,)),
    Verb("knowledge:related-list", "knowledge", "list", "Discover", "Find the Concepts near one Concept.",
         "List the Concepts near a Concept, with the reason: links an editor confirmed (with the explanation they wrote), aliases, and Concepts that appear together with it on Stories and References. "
         "The Concept is found exactly, by node key, #hashtag, name or alias; it is never created or matched loosely. --limit sets how many (default 15).",
         ("papyrus knowledge related list city-council",), sub_noun="related", positionals=(CONCEPT,)),
    Verb("knowledge:concepts-adopt", "knowledge", "adopt", "Curate", "Adopt a proposed Concept.",
         f"Accept a proposed Concept and confirm the mentions found for it. The same as proposals approve concept:<node key>. {REVISION_HELP} {ACTOR_HELP} Name the Concept by node key, id or lineage id.",
         ("papyrus knowledge concepts adopt person--ada-lovelace --revision 2026-12-07T10:00:00Z",), sub_noun="concepts", positionals=(CONCEPT,), flags=REVISION_FLAG),
    Verb("knowledge:concepts-create", "knowledge", "create", "Curate", "Create a Concept, with its other names and its description.",
         f"Create an accepted Concept (or find the one that has the name): --name is its name, --kind its kind (an editor's own Concept by default; person, organization, software and so on make that kind), --aliases its other names separated by semicolons, --description what it is. It refuses a name or alias another Concept of the kind holds, and a name that looks like one (the same name with or without \"The\", an acronym and the name it abbreviates such as NTSB and National Transportation Safety Board, a surname and the one full name that has it, an organization name that starts or ends another's): the refusal names that Concept, so add your name to it (concepts edit-aliases) instead of making a second one. If it is a different thing (two people with one surname, Open Source and Open Source Initiative), repeat the command with --distinct-from KEY (the flagged Concept; it can be given again, or on the tools as a list or keys separated by semicolons): the Concept is made and the answer is recorded; a same-name or alias clash is never bypassed. Editors and agents get the same check, from indexes. "
         f"It runs on your sign-in, with no AWS credentials. Then give it a page (concepts set-page) and tag a Story with it (stories concepts link). {ACTOR_HELP}",
         ('papyrus knowledge concepts create --kind person --name "Arthur Samuel" --aliases "A. L. Samuel" --description "American computer scientist who coined machine learning."', 'papyrus knowledge concepts create --name "Post-quantum cryptography" --aliases "PQC; quantum-safe cryptography" --description "Encryption designed to resist quantum computers."',),
         sub_noun="concepts"),
    Verb("knowledge:concepts-describe", "knowledge", "describe", "Curate", "Set a Concept's description.",
         f"Set the words the Concept's page uses. A person's words are marked reviewed; an agent's are marked AI-edited and the page says so. Publish them with concepts publish-page. {ACTOR_HELP}",
         ('papyrus knowledge concepts describe post-quantum-cryptography --text "Encryption designed to resist quantum computers."',), sub_noun="concepts", positionals=(CONCEPT,)),
    Verb("knowledge:concepts-accept-description", "knowledge", "accept-description", "Curate", "Accept the description a Concept already has.",
         f"Accept the description a Concept has as it stands, so its page uses it. {ACTOR_HELP}", ("papyrus knowledge concepts accept-description post-quantum-cryptography",), sub_noun="concepts", positionals=(CONCEPT,)),
    Verb("knowledge:concepts-set-page", "knowledge", "set-page", "Curate", "Decide whether a Concept has a public page.",
         f"--set yes gives the Concept a page and publishes it now (a tag of it then shows on the live Story page); no records that it has none (a Story tagged with it is told the tag will not show); "
         f"machine hands the decision back to the extractor. {ACTOR_HELP}", ("papyrus knowledge concepts set-page post-quantum-cryptography --set yes",), sub_noun="concepts", positionals=(CONCEPT,)),
    Verb("knowledge:concepts-publish-page", "knowledge", "publish-page", "Curate", "Write and publish a Concept's page from its current words.",
         "Writes the page of an editor Concept from its name, aliases and accepted description and publishes it, with the review stamp its words earn (AI-edited words say so). Run it again after describe. "
         "The site does the writing; no AWS credentials. A Concept set to have no page is refused: set-page --set yes first.", ("papyrus knowledge concepts publish-page post-quantum-cryptography",),
         sub_noun="concepts", positionals=(CONCEPT,)),
    Verb("knowledge:concepts-merge", "knowledge", "merge", "Curate", "Merge a duplicate Concept into the one that stays.",
         "Merge a duplicate Concept into another: the duplicate is retired, its name and aliases become aliases of the Concept that stays, and its links move to it. An editor's sign-in is enough, on the command line and on the hosted tools, for a person or an agent working in that session; --auth iam does it with AWS credentials. "
         "--into names the Concept that stays. --revision is the duplicate's revision. --dry-run shows what would change and writes nothing. Afterwards rebuild the registry and the snapshot, then run the wiki sync.",
         ("papyrus knowledge concepts merge person--ada-l --into person--ada-lovelace --revision 2026-12-07T10:00:00Z --dry-run",),
         sub_noun="concepts", positionals=(Positional("duplicate", "duplicate"),), flags=REVISION_FLAG),
    Verb("knowledge:concepts-change-kind", "knowledge", "change-kind", "Curate", "Change a Concept's kind.",
         "Give a Concept another kind (person, organization, place and the site's other kinds): its key changes with it and its links follow. An editor's sign-in is enough, on the command line and on the hosted tools, "
         "for a person or an agent working in that session; --auth iam does it with AWS credentials. --kind is the new kind. --dry-run shows what would change and writes nothing.",
         ("papyrus knowledge concepts change-kind person--ada-lovelace --kind organization --dry-run",), sub_noun="concepts", positionals=(CONCEPT,)),
    # --- knowledge sections ---
    Verb("knowledge:sections-list", "knowledge", "list", "Discover", "List the site's sections.",
         "List the sections an accepted Reference or a Story can be put in, in display order. --include-disabled also lists the hidden ones.",
         ("papyrus knowledge sections list",), sub_noun="sections"),
    Verb("knowledge:sections-show", "knowledge", "show", "Discover", "Read one section.",
         "Read a section by its id, slug or name: its mission, policy, type and whether it is enabled.",
         ("papyrus knowledge sections show security",), sub_noun="sections", positionals=(Positional("section", "section"),)),
    Verb("knowledge:sections-create", "knowledge", "create", "Structure", "Create a section.",
         "Create a section named by its slug (lowercase letters, digits and hyphens). --title, --editorial-mission and --editorial-policy are required. The new section starts hidden so it changes nothing a reader sees; "
         "pass --enabled to show it at once. --type is canonical (the default) or floating, and --sort-order places it (the default is last).",
         ('papyrus knowledge sections create security --title "Security" --editorial-mission "Cover security." --editorial-policy "Name sources."',),
         sub_noun="sections", positionals=(Positional("id", "slug"),)),
    # --- knowledge relations ---
    Verb("knowledge:relations-list", "knowledge", "list", "Discover", "List relations between Concepts.",
         f"List relations between Concepts, with --state proposed (the default), accepted, rejected or all. Each row has an id to give to proposals show, approve or reject. Over the hosted tool --concept is required (the Concept whose relations to list); "
         f"the command line also takes --all for every Concept's relations. {PAGE_HELP}",
         ("papyrus knowledge relations list --concept city-council", "papyrus knowledge relations list --state accepted --concept city-council"), sub_noun="relations", cli_flags={"all": "all"}),
)

# --- remaining editorial groups (PPY-e509d3): the section and doctrine editing that ran as the old ``sections`` group ---
_SECTIONS_EDITING = "section_editing:"
VERBS += (
    wrapped("knowledge", "import-from-file", "newsroom_commands:newsroom_import_sections", "Structure", "Create the sections a seed file lists that the site lacks.",
            "Usage: [--config FILE] [--tenant ID]. Reads the section seed file and adds each section the site lacks. A section that exists is never changed.",
            "--config corpora/newsroom-sections.yml", sub_noun="sections", lane=CLI_ANY, writes=True, options=_options(text="config tenant")),
    Verb("knowledge:sections-update", "knowledge", "update", "Structure", "Change a section's mission, policy, guidance or whether it shows.",
         "Change a section by --id. Give any of --editorial-mission, --editorial-policy, --assignment-guidance and --kill-criteria (the text itself; an empty --assignment-guidance or --kill-criteria clears it, "
         "mission and policy can never be empty) and --enabled (show the section) or --enabled=false (hide it). Only what you give changes, and text equal to what is stored is not a change. "
         "--dry-run reports the changes and writes nothing. On the command line each text flag also has a -file form (--editorial-policy-file policy.md) that reads the text from a file on this machine; "
         "the hosted tools take the text inline.",
         ('papyrus knowledge sections update --id agents --enabled', 'papyrus knowledge sections update --id security --editorial-policy "Name sources." --dry-run',
          "papyrus knowledge sections update --id security --editorial-policy-file policy.md"),
         sub_noun="sections", required=("id",),
         cli_flags={"editorialMissionFile": "editorial-mission-file", "editorialPolicyFile": "editorial-policy-file", "assignmentGuidanceFile": "assignment-guidance-file",
                    "killCriteriaFile": "kill-criteria-file"},
         local_inputs=("editorialMissionFile", "editorialPolicyFile", "assignmentGuidanceFile", "killCriteriaFile")),
    Verb("knowledge:sections-list-concepts", "knowledge", "list-concepts", "Structure", "List a section's core concepts.",
         "List the core concepts every agent working in a section knows, in the order they were added, with each one's note and whether it is still core.",
         ("papyrus knowledge sections list-concepts --section security",), sub_noun="sections", required=("section",)),
    Verb("knowledge:sections-link-concept", "knowledge", "link-concept", "Structure", "Add a core concept to a section.",
         "Add a Concept to a section's core concepts, or change its note. --concept is a name, an alias, a hashtag or a node key; an unknown name fails unless --create makes an editor Concept "
         "(--display-name gives other capitals for the same words). --dry-run says what would change and writes nothing.",
         ("papyrus knowledge sections link-concept --section security --concept city-council --note 'The local council.'",), sub_noun="sections", required=("section", "concept")),
    Verb("knowledge:sections-unlink-concept", "knowledge", "unlink-concept", "Structure", "Remove a core concept from a section.",
         "Remove a Concept from a section's core concepts. --concept is a name, an alias, a hashtag or a node key. --dry-run says what would change and writes nothing.",
         ("papyrus knowledge sections unlink-concept --section security --concept city-council --dry-run",), sub_noun="sections", required=("section", "concept")),
    wrapped("knowledge", "translate-labels", "section_labels:sections_labels", "Structure", "Translate section names and descriptions into other languages.",
            "Usage: (--language TAG [--language TAG ...] | --approved-file FILE [--reviewed-by TEXT]) [--descriptions-file FILE] [--section ID ...] [--dry-run] [--json]. Needs AWS "
            "credentials, so run it as papyrus --auth iam knowledge sections translate-labels. A clean label is current; a held one raises a review request.",
            "--language es-419 --dry-run", sub_noun="sections", lane=OPERATOR_WRITE, writes=True,
            options=_options(text="approved-file reviewed-by descriptions-file", repeated="language section", switch="dry-run json")),
    wrapped("knowledge", "import-from-file", "newsroom_commands:newsroom_import_doctrine", "Structure", "Create the doctrine records a seed file lists that the site lacks.",
            "Usage: --config FILE. One-time import of the publication's mission and policy: it creates what is absent and never touches what exists.",
            "--config corpora/publication-doctrine.yml", sub_noun="doctrine", lane=CLI_ANY, writes=True, options=_options(text="config"), required=("config",)),
    wrapped("knowledge", "update", f"{_SECTIONS_EDITING}doctrine_update", "Structure", "Set the publication's mission or policy from a Markdown file.",
            "Usage: --kind mission|policy --file MD [--dry-run]. It writes unless --dry-run is given.", "--kind mission --file mission.md --dry-run", sub_noun="doctrine", lane=CLI_ANY, writes=True,
            options=_options(text="file tenant", switch="dry-run", kind=_choice("mission", "policy")), required=("kind", "file")),
)

# --- knowledge operator commands (legacy-routes slice) --------------------------------------------------------------------------------------------
# Command-line commands that pass the words after them, unparsed, to the function they always ran, as (sub-noun, verb, stage, function, summary, signed-in). A command an editor runs
# signed in is marked True; the rest need AWS credentials (papyrus --auth iam; the knowledge container passes it after the verb).
_SNAPSHOT = "knowledge_snapshot.commands:"
_WIKI = "knowledge_wiki.commands:"
_GROUP_COMMANDS = "papyrus.operator.group_commands:"
_ONTOLOGY = "ontology_enrichment:"
_TOPICS = "categories_commands:"
_LABELS = "entity_labels_commands:"
_RELATIONS = "relations_commands:"


def _rows(rows: tuple[tuple, ...]) -> tuple[Verb, ...]:
    """One verb for each row; ``_FLAGS`` must name the flags of every row, so a verb cannot be added without them."""
    verbs = []
    for sub, verb, stage, function, summary, signed_in, writes in rows:
        options, required, *positionals = _FLAGS[f"{sub} {verb}"]
        verbs.append(wrapped("knowledge", verb, function, stage, summary, _HELP.get(f"{sub} {verb}", summary), "--help", sub_noun=sub, lane=CLI_ANY if signed_in else OPERATOR_WRITE,
                             writes=writes, options=options, required=required, positionals=tuple(positionals[0]) if positionals else ()))
    return tuple(verbs)


_ACTOR_HELP = "Give --actor ai|human (an AI agent, or a person; there is no default) and --actor-name for the name."
_HELP: dict[str, str] = {
    "concepts import-relation-types": "Import the relation-type vocabulary. It writes at once: it has NO --dry-run.",
    "concepts backfill-relations": "Backfill the relations between Concepts. It writes unless --dry-run is given.",
    "concepts link": "Link two Concepts and say in words how they relate (--note). --key and --to are each a node key, node id or lineage id; running it again replaces the words.",
    "concepts rename": f"Rename a Concept. {_ACTOR_HELP}",
    "concepts edit-aliases": f"Add an alias to a Concept (--add NAME), or take one off (--remove NAME): give one of the two. {_ACTOR_HELP}",
    "concepts list-duplicates": "List the pairs of accepted Concepts in which one duplicates the other, with the rule and the merge command. It reads only.",
    "concepts write-registry": "Write the Concept registry JSON that knowledge runs extract-concepts reads with --registry.",
    "concepts migrate-tags": "Move legacy Concept tags to the current kind of tag. It is a dry run unless --apply is given; --site or --corpus-key keeps the References of those corpora.",
    "concepts backfill-labels": "Give every Concept its language and its name rows (the names it is found by). Run once after the release that adds them. It is a dry run unless --apply is given.",
    "concepts localize-labels": "Name one Concept in other languages (--concept with --language), or --needed for the Concepts that pages are waiting for. A clean label is current; a held one raises a review request.",
    "concepts list-labels": "Show every name of one Concept in every language: role, text, origin, state.",
    "corpus query": "Query the shared knowledge engine: ranked records around a query text (--query), anchors (--anchor KIND:ID) or an input file (--input FILE, or - for standard input). It prints one JSON object; with no query it still succeeds, with an empty one.",
    "runs start": "Run the site's knowledge run once, now, besides its weekly run. For the site's admin; an agent names the person who instructed it and quotes them. It is paid: its model calls "
                  "count against the site's AI budget, and it does not start when the budget has no room. One run is under way at a time. --dry-run says what it would set aside and whether the "
                  "budget has room, and starts nothing.",
    "runs undo": "Undo one knowledge run (--run-id). It is a dry run unless --apply is given.",
    "runs restore": "Restore what an undone knowledge run changed (--run-id). It is a dry run unless --apply is given.",
}


_FLAGS: dict[str, tuple] = {
    "runs run-cloud-stage": (_options(text="stage"), ("stage",)),
    "runs list": (_options(text="site region table", positive="last", switch="json"), ("site",)),
    "runs start": (_options(switch="dry-run json"), ()),
    "runs undo": (_options(text="run-id live-out amplify-outputs", switch="apply json"), ("run-id",)),
    "runs restore": (_options(text="run-id amplify-outputs", switch="apply json"), ("run-id",)),
    "runs publish": (_options(text="identity trends entities corpus-id corpus-key actor-name monitor-records monitor-ledger reference-documents category-set stop-words vocabulary amplify-outputs types",
                              switch="apply skip-front-matter monitor-full confirm-resolved json", parallel=WORKERS), ()),
    "runs extract-concepts": (_options(text="corpus extraction-snapshot vocabulary out registry cache usage-out"), ("corpus", "extraction-snapshot", "vocabulary", "out")),
    "snapshot write": (_options(text=SNAPSHOT_TEXT, switch="allow-deletions reproject json", **SNAPSHOT_SPECIAL), ()),
    "snapshot archive": (_options(text=SNAPSHOT_TEXT, switch="allow-deletions replace json", **SNAPSHOT_SPECIAL), ()),
    "corpus export": (_options(text="out types monitor-sources corpus-key as-of monitor-records-out reference-documents-bucket reference-documents-out reference-documents-extractor bucket static-dir amplify-outputs",
                               switch="records-in-topic-model reference-documents-accepted json", positive="monitor-weeks"), ("out",)),
    "corpus query": (_options(text="input query site", repeated="anchor include-kind exclude-kind include-message-kind exclude-message-kind include-assignment-type exclude-assignment-type",
                              whole="max-tokens depth top-k", profile=_choice("researcher", "reporter", "reporting", "editor", "reviewer", "chat"),
                              format=_choice("structured", "markdown", "both"), execution=_choice("auto", "remote", "local")), ()),
    "corpus update-vector-index": (_options(text="corpus-id category-set-id", repeated="reference-id", whole="max-references max-chunks-per-reference chunk-words batch-size progress-every workers",
                                            switch="no-source-vectors no-passage-vectors no-ontology-vectors no-concept-cards include-ontology-vectors force dry-run",
                                            action=_choice("audit", "sync", "rebuild")), ()),
    "signals report-concepts": (_options(text="corpus-key node-kinds run-id now input", whole="limit trend-window-days pagerank-iterations max-nodes-per-reference", number="pagerank-damping", switch="json",
                                         report_type=_choice("all", "popularity", "trending", "pagerank")), ("corpus-key",)),
    "signals report-trends": (_options(text="corpus-key date category category-key topic coverage-key sections run-id input", whole="since-days limit", switch="json"), ("corpus-key",)),
    "wiki sync": (_options(text="public-kinds vocabulary section topics-section beats-config beats-category-set topics-url topic-sections run-id tenant amplify-outputs reference-documents monitor-records beat-href types",
                           switch="apply no-topics json", positive="subtopic-min-items items-per-topic", parallel=WORKERS), ()),
    "wiki publish": (_options(text="page actor-name on section tenant amplify-outputs rebuild-app-id rebuild-branch", switch="all-drafts apply no-trigger json keep-stamps", actor=_choice("ai", "human")), ("actor",),
                     (Positional("page", "page"),)),
    "proposals name-cluster": (_options(text=f"uid name {ACTOR_NAMES} amplify-outputs", switch="dry-run"), ("uid", "name", "actor")),
    "concepts rename": (_options(text=f"key name {ACTOR_NAMES} amplify-outputs", switch="dry-run"), ("key", "name", "actor")),
    "concepts edit-aliases": (_options(text=f"key add remove {ACTOR_NAMES} amplify-outputs", switch="dry-run"), ("key", "actor")),
    "concepts link": (_options(text="key to note amplify-outputs", switch="dry-run"), ("key", "to", "note")),
    "concepts list-duplicates": (_options(text="kind amplify-outputs", switch="json"), ()),
    "concepts write-registry": (_options(text="out vocabulary amplify-outputs"), ("out",)),
    "concepts import-relation-types": (_options(text="config"), ()),
    "concepts backfill-relations": (_options(text="config", switch="dry-run"), ()),
    "concepts migrate-tags": (_options(text="site corpus-key", positive="limit", switch="apply dry-run json"), ()),
    "concepts backfill-labels": (_options(positive="limit", switch="apply json"), ()),
    "concepts list-labels": (_options(text="concept", switch="json"), ("concept",)),
    "concepts localize-labels": (_options(text="concept", repeated="language", number="ceiling-usd", switch="needed sweep dry-run json"), ()),
    "ontology check-ready": (_options(switch="json"), ()),
    "ontology show-status": (_options(text=ONTOLOGY_RELATIONS, whole="limit", switch="json ranked include-operational deep-context"), ()),
    "ontology remove-duplicates": (_options(text=ONTOLOGY_CONCEPTS, whole="limit", number="threshold", switch="dry-run json ranked include-operational"), ()),
    "ontology diagnose": (_options(whole="limit", switch="json deep-context"), ()),
    "ontology rank": (_options(whole="limit", switch="json include-operational skip-freshness deep-context"), ()),
    "ontology explain": (_options(text=ONTOLOGY_RELATIONS, whole="limit", switch="dry-run json ranked include-operational force no-llm"), ()),
    "ontology profile": (_options(text=ONTOLOGY_CONCEPTS, whole="limit", switch="dry-run json ranked include-operational force no-llm"), ()),
    "ontology associate": (_options(text=ONTOLOGY_CONCEPTS, whole="limit", number="threshold", switch="dry-run json ranked include-operational"), ()),
    "ontology recompute-authority": (_options(text=f"{ONTOLOGY_CONCEPTS} lineage-id node-key corpus-id", whole="limit", switch="dry-run json include-operational deep-context"), ()),
    "topics import-steering": (_options(text=f"{STEERING_FILES} bundle topic-governance-snapshot corpus-key corpus classifier"), ()),
    "topics import-config": (_options(text=STEERING_FILES), ()),
    "topics write-sandbox-steering-config": (_options(text="config output bucket amplify-outputs"), ("output",)),
    "topics export-category-set": (_options(text="category-set output"), ("category-set", "output")),
    "topics export-category-tree": (_options(text="category-set output"), ("category-set", "output")),
    "topics export-steering-feedback": (_options(text="category-set output"), ("category-set", "output")),
    "topics export-lexical-steering": (_options(text="output lexical-config"), ("output",)),
    "topics export-classifier-seed-manifest": (_options(text="category-set corpus-key output config"), ("category-set", "corpus-key", "output")),
    "topics import-projection": (_options(text="bundle config category-set target-corpus-key authority-corpus-key target-corpus-id authority-corpus-id classifier"), ("bundle",)),
    "topics create-draft": (_options(text="from-category-set title actor id description reason", switch="dry-run"), ("from-category-set", "title")),
    "topics add-draft-topic": (_options(text="category-set display-name actor category-key parent-key lineage short-title subtitle description aliases reason", whole="rank", switch="pinned dry-run"),
                               ("category-set", "display-name")),
    "topics update-draft-topic": (_options(text="category display-name short-title subtitle description aliases reason", whole="rank", switch="dry-run"), ("category",)),
    "topics archive-draft-topic": (_options(text="category reason", switch="dry-run"), ("category",)),
    "topics promote-draft": (_options(text="category-set reason", switch="dry-run"), ("category-set",)),
    "topics rebuild-roots": (_options(text=f"{STEERING_FILES} corpus-key classifier root-range run-id output-dir biblicus-workdir category-set extraction-snapshot actor reason draft-id", switch="yes dry-run"), ("yes",)),
    "topics promote-rebuilt-roots": (_options(text=f"{STEERING_FILES} category-set reason run-id output-dir biblicus-workdir extraction-snapshot", switch="yes dry-run"), ("category-set", "yes")),
    "topics review-proposal": (_options(text="proposal proposal-id action actor target-category-set note display-name short-title subtitle description", switch="dry-run"), ()),
    "topics reset": (_options(text=f"{STEERING_FILES} category-set corpus-key classifier output-dir", switch="yes dry-run"), ("yes",)),
    "topics run-curation-cycle": (_options(text=f"{STEERING_FILES} output-dir biblicus-workdir"), ()),
    "topics write-config": (_options(text="out stop-words"), ("out",)),
}


VERBS += _rows((
    ("runs", "run-cloud-stage", "Operate", _SNAPSHOT + "knowledge_cloud_run", "Run one stage of the scheduled cloud knowledge run.", False, True),
    ("runs", "list", "Operate", _SNAPSHOT + "knowledge_runs", "List the knowledge runs and their results.", False, False),
    ("runs", "start", "Operate", "parity.J01_knowledge_run:knowledge_runs_start", "Start the site's knowledge run once, now.", False, True),
    ("runs", "undo", "Operate", _SNAPSHOT + "knowledge_run_undo", "Undo one knowledge run (a dry run unless --apply).", False, True),
    ("runs", "restore", "Operate", _SNAPSHOT + "knowledge_run_restore", "Restore what an undone knowledge run changed (a dry run unless --apply).", False, True),
    ("runs", "publish", "Operate", _SNAPSHOT + "knowledge_publish_run", "Import a workstation run's clusters and Concepts.", False, True),
    ("runs", "extract-concepts", "Operate", _SNAPSHOT + "knowledge_extract_entities", "Find the Concepts named in a corpus's extracted texts.", False, True),
    ("snapshot", "write", "Operate", _SNAPSHOT + "knowledge_snapshot", "Write the public knowledge files for a site.", False, True),
    ("snapshot", "archive", "Operate", _SNAPSHOT + "knowledge_archive", "Archive the week's knowledge snapshot under its history.", False, True),
    ("corpus", "export", "Operate", _SNAPSHOT + "knowledge_corpus_export", "Export a site's published items as a Biblicus-ready folder.", False, False),
    ("corpus", "query", "Discover", _GROUP_COMMANDS + "knowledge_query_corpus", "Query the shared knowledge engine for ranked records.", True, False),
    ("corpus", "update-vector-index", "Operate", _GROUP_COMMANDS + "knowledge_update_vector_index", "Update the vector index the knowledge query reads.", False, True),
    ("signals", "report-concepts", "Operate", _GROUP_COMMANDS + "knowledge_report_concepts", "Report how Concepts are moving in the reference signals.", False, False),
    ("signals", "report-trends", "Operate", _GROUP_COMMANDS + "knowledge_report_trends", "Report the trends in the reference signals.", False, False),
    ("wiki", "sync", "Operate", _WIKI + "knowledge_wiki_sync", "Write wiki drafts for accepted Concepts and topics.", False, True),
    ("wiki", "publish", "Operate", _WIKI + "knowledge_wiki_publish", "Publish reviewed wiki drafts with a review stamp.", False, True),
    ("proposals", "name-cluster", "Curate", _SNAPSHOT + "knowledge_clusters_name", "Name a topic cluster (--actor ai or human).", False, True),
    ("concepts", "rename", "Curate", _SNAPSHOT + "knowledge_entities_rename", "Rename a Concept.", True, True),
    ("concepts", "edit-aliases", "Curate", _SNAPSHOT + "knowledge_entities_alias", "Add an alias to a Concept, or take one off.", True, True),
    ("concepts", "link", "Curate", _SNAPSHOT + "knowledge_entities_link", "Link two Concepts with the words that say how they relate.", True, True),
    ("concepts", "list-duplicates", "Structure", _SNAPSHOT + "knowledge_entities_duplicates", "List pairs of accepted Concepts where one duplicates the other.", False, False),
    ("concepts", "write-registry", "Structure", _SNAPSHOT + "knowledge_entities_registry", "Write the Concept registry file the extraction reads.", False, False),
    ("concepts", "import-relation-types", "Structure", _RELATIONS + "relations_import_types", "Import the relation-type vocabulary.", False, True),
    ("concepts", "backfill-relations", "Structure", _RELATIONS + "relations_backfill", "Backfill the relations between Concepts.", False, True),
    ("concepts", "migrate-tags", "Structure", _RELATIONS + "relations_migrate_concept_tags", "Move old Concept tags to the current kind of tag.", False, True),
    ("concepts", "backfill-labels", "Structure", _LABELS + "relations_label_backfill", "Give every Concept its language and name rows.", False, True),
    ("concepts", "list-labels", "Structure", _LABELS + "relations_labels", "Show every name of a Concept in every language.", True, False),
    ("concepts", "localize-labels", "Structure", _LABELS + "relations_localize", "Name a Concept in other languages.", False, True),
    ("ontology", "check-ready", "Structure", _ONTOLOGY + "ontology_preflight", "Check that the ontology is ready to enrich.", False, False),
    ("ontology", "show-status", "Structure", _ONTOLOGY + "ontology_status", "Show the state of the ontology enrichment.", False, False),
    ("ontology", "remove-duplicates", "Structure", _ONTOLOGY + "ontology_dedupe", "Remove duplicate ontology entries.", False, True),
    ("ontology", "diagnose", "Structure", _ONTOLOGY + "ontology_doctor", "Diagnose problems in the ontology.", False, True),
    ("ontology", "rank", "Structure", _ONTOLOGY + "ontology_rank", "Rank ontology entries.", False, True),
    ("ontology", "explain", "Structure", _ONTOLOGY + "ontology_explain", "Explain how an ontology entry was scored.", False, True),
    ("ontology", "profile", "Structure", _ONTOLOGY + "ontology_profile", "Profile the ontology.", False, True),
    ("ontology", "associate", "Structure", _ONTOLOGY + "ontology_associate", "Associate ontology entries with each other.", False, True),
    ("ontology", "recompute-authority", "Structure", _ONTOLOGY + "ontology_recompute_authority", "Recompute each ontology entry's authority.", False, True),
    ("topics", "import-steering", "Structure", _TOPICS + "categories_import_steering", "Import a steering file for the topic classifier.", False, True),
    ("topics", "import-config", "Structure", _TOPICS + "categories_import_config", "Import a topic configuration.", False, True),
    ("topics", "write-sandbox-steering-config", "Structure", _TOPICS + "categories_sandbox_steering_config", "Write a sandbox steering configuration.", False, True),
    ("topics", "export-category-set", "Structure", _TOPICS + "categories_export_category_set", "Export a category set.", False, False),
    ("topics", "export-category-tree", "Structure", _TOPICS + "categories_export_category_tree", "Export a category tree.", False, False),
    ("topics", "export-steering-feedback", "Structure", _TOPICS + "categories_export_steering_feedback", "Export the feedback that steers the topics.", False, False),
    ("topics", "export-lexical-steering", "Structure", _TOPICS + "categories_export_lexical_steering", "Export the lexical steering of the topics.", False, False),
    ("topics", "export-classifier-seed-manifest", "Structure", _TOPICS + "categories_export_classifier_seed_manifest", "Export the classifier's seed manifest.", False, False),
    ("topics", "import-projection", "Structure", _TOPICS + "categories_import_projection", "Import a topic projection.", False, True),
    ("topics", "create-draft", "Structure", _TOPICS + "categories_draft_create", "Create a draft topic set.", False, True),
    ("topics", "add-draft-topic", "Structure", _TOPICS + "categories_draft_add_topic", "Add a topic to a draft topic set.", False, True),
    ("topics", "update-draft-topic", "Structure", _TOPICS + "categories_draft_update_topic", "Change a topic in a draft topic set.", False, True),
    ("topics", "archive-draft-topic", "Structure", _TOPICS + "categories_draft_archive_topic", "Archive a topic in a draft topic set.", False, True),
    ("topics", "promote-draft", "Structure", _TOPICS + "categories_draft_promote", "Make a draft topic set the current one.", False, True),
    ("topics", "rebuild-roots", "Structure", _TOPICS + "categories_rebuild_roots", "Rebuild the root topics as a draft.", False, True),
    ("topics", "promote-rebuilt-roots", "Structure", _TOPICS + "categories_rebuild_roots_promote", "Make the rebuilt root topics the current ones.", False, True),
    ("topics", "review-proposal", "Structure", _TOPICS + "categories_review_proposal", "Review a proposed topic change.", False, True),
    ("topics", "reset", "Structure", _TOPICS + "categories_reset", "Reset the topic set to its starting point.", False, True),
    ("topics", "run-curation-cycle", "Structure", _TOPICS + "categories_run_curation_cycle", "Run one curation cycle over the topics.", False, True),
    ("topics", "write-config", "Structure", _SNAPSHOT + "knowledge_topic_config", "Write the topic model configuration with its stop words.", False, True),
))
# --- end knowledge operator commands ---


def _rows(result: dict, key: str) -> list[str]:
    lines = []
    for row in result[key]:
        status = row.get("status") or row.get("state") or ""
        title = row.get("title") or row.get("predicate") or ""
        lines.append("\t".join(str(part) for part in (row["id"], status, title, row.get("revision") or "")))
    lines.append(f"{len(result[key])} of {result.get('total', len(result[key]))}" + (f"; next: --next-token {result['nextToken']}" if result.get("nextToken") else ""))
    return lines


@tolerant
def _related(result: dict, arguments: dict) -> list[str]:
    head = result["concept"]
    lines = [f"concepts\trelated\t{head['name']}\t{head['nodeKey']}\tcarried by {result['carriers']['stories']} stories and {result['carriers']['references']} References"]
    for entry in result["related"]:
        if entry["reason"] == "cooccurrence":
            detail = f"together on {entry['count']} of {entry['sampled']}\tlift {entry['lift']}\tstrength {entry['strength']}"
        else:
            detail = f"{entry['predicate']}\t{entry.get('explanation') or ''}"
        lines.append("\t".join(["concepts", "related", entry["name"], str(entry["nodeKey"]), entry["reason"], detail]))
    return [*lines, f"concepts\trelated\t{len(result['related'])} related concept(s); {result['requests']} request(s)"]


TEXT_RENDERERS = {
    "knowledge proposals list": tolerant(lambda result, arguments: _rows(result, "proposals")),
    "knowledge relations list": tolerant(lambda result, arguments: _rows(result, "relations")),
    "knowledge related list": _related,
}
