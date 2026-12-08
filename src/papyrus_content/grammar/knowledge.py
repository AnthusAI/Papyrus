"""The ``papyrus knowledge`` commands."""
from ._text import tolerant
from ..command_registry import Former, Group, Positional, Verb, OPERATOR_WRITE, RID, QUERY, PAGE_HELP

GROUP = Group("knowledge", "Knowledge & Distribution", "The newsroom's shared knowledge: Concepts, sections and relations.", ("Discover", "Curate", "Structure"),
              {"proposals": "Concepts, topic clusters and relations waiting for a decision.", "concepts": "Concepts that tag Stories and References.",
               "sections": "The site's sections.", "relations": "Relations between Concepts."}, cli_migrated=True)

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
    Verb("references:concept-search", "knowledge", "search", "Discover", "Find Concepts by a phrase, or list them all.",
         f"Find accepted Concepts matching the phrase: a name or alias match comes first, then (where the site has a concept index) the nearest by meaning. Each hit says whether it has a public page, how many Stories and References carry it, and whether it may duplicate another. "
         f"A Concept is a named topic, person or organisation that Stories and References are tagged with. --list lists every accepted Concept alphabetically instead. --limit sets how many hits (default 10).",
         ('papyrus knowledge concepts search "city council"', "papyrus knowledge concepts search --list"), sub_noun="concepts", positionals=(QUERY,)),
    Verb("references:concept-get", "knowledge", "show", "Discover", "Read one Concept.",
         "Read a Concept by its id.", ("papyrus knowledge concepts show concept-42",), sub_noun="concepts", positionals=(RID,)),
    Verb("knowledge:concepts-related", "knowledge", "related", "Discover", "Find the Concepts near one Concept.",
         "List the Concepts near a Concept, with the reason: links an editor confirmed (with the explanation they wrote), aliases, and Concepts that appear together with it on Stories and References. "
         "The Concept is found exactly, by node key, #hashtag, name or alias; it is never created or matched loosely. --limit sets how many (default 15).",
         ("papyrus knowledge concepts related city-council",), sub_noun="concepts", positionals=(CONCEPT,)),
    Verb("knowledge:concepts-adopt", "knowledge", "adopt", "Curate", "Adopt a proposed Concept.",
         f"Accept a proposed Concept and confirm the mentions found for it. The same as proposals approve concept:<node key>. {REVISION_HELP} {ACTOR_HELP} Name the Concept by node key, id or lineage id.",
         ("papyrus knowledge concepts adopt person--ada-lovelace --revision 2026-12-07T10:00:00Z",), sub_noun="concepts", positionals=(CONCEPT,), flags=REVISION_FLAG),
    Verb("knowledge:concepts-merge", "knowledge", "merge", "Curate", "Merge a duplicate Concept into the one that stays.",
         "Merge a duplicate Concept into another: the duplicate is retired, its name and aliases become aliases of the Concept that stays, and its links move to it. It needs AWS credentials, so run it as papyrus --auth iam knowledge concepts merge. "
         "--into names the Concept that stays. --revision is the duplicate's revision. --dry-run shows what would change and writes nothing. Afterwards rebuild the registry and the snapshot, then run the wiki sync.",
         ("papyrus knowledge concepts merge person--ada-l --into person--ada-lovelace --revision 2026-12-07T10:00:00Z --dry-run",),
         sub_noun="concepts", lane=OPERATOR_WRITE, positionals=(Positional("duplicate", "duplicate"),), flags=REVISION_FLAG),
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

# The second words the old dispatch still serves for this group until their own slices move them. ``concepts`` is a grammar noun now, so only its old
# relation-maintenance commands (three words) are listed.
LEGACY_ROUTES = (
    "ontology", "query", "vector-index", "signals", "topics", "publish-run", "snapshot", "archive", "topic-config", "extract-entities", "cloud-run", "runs",
    "corpus", "entities", "clusters", "run", "wiki",
    "concepts import-types", "concepts backfill", "concepts migrate-concept-tags", "concepts label-backfill", "concepts labels", "concepts localize",
)

FORMER = (
    Former("knowledge entities list", ("knowledge proposals list", "knowledge concepts search")),
    Former("knowledge entities accept", ("knowledge concepts adopt", "knowledge proposals approve")),
    Former("knowledge entities reject", ("knowledge proposals reject",)),
    Former("knowledge entities merge", ("knowledge concepts merge",)),
    Former("knowledge clusters list", ("knowledge proposals list",)),
    Former("knowledge clusters accept", ("knowledge proposals approve",)),
    Former("knowledge clusters reject", ("knowledge proposals reject",)),
    Former("knowledge relations accept", ("knowledge proposals approve",)),
    Former("knowledge relations reject", ("knowledge proposals reject",)),
)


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
    "knowledge concepts related": _related,
}
