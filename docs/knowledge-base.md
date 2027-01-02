# Knowledge base

Specifications: [the knowledge chapter](../features_backend/knowledge/README.md) lists the features that prove what this page describes, in reading order.

Each publication keeps what it knows as data in its own backend: accepted references, a topic tree, and a graph of entities and relations. Agents and editors read it; Papyrus does not train on it.

Status words used here: Live, Beta, Not built yet.

## Concepts wiki (Live)

`/newsroom/concepts` is a wiki of concepts for editors. It sits in the newsroom, so it is for signed-in editors and not for the public. Each page is a concept: an entity in the knowledge graph that the newsroom has reported on, researched or cited. A page shows what it is, what it connects to and the references behind it. The front page is an ordinary content item with the slug `wiki-index`, and it lists recently edited concepts and all concepts. Code: `lib/wiki.ts`.

## Searching concepts (Live)

`papyrus knowledge concepts search "free text"` finds accepted concepts by name and by meaning. Names come first and are matched without regard to case, spaces or punctuation: an exact name or alias, then one that starts with the words, then one that has every typed word as the start of a word ("copyright" finds "AI and copyright"), then any piece of a name or alias. Meaning comes from the `concept_card` and `ontology_concept_profile` vectors only and follows the name matches; the order is relevance, never how many stories carry a concept. The names are read with one paged query on the `versionState` index (the `current` partition), never a list of the concept table; a word index would make this O(matches) and is not needed at today's concept counts. `papyrus knowledge concepts show <id>` takes the node key, the lineage id or the record id. `papyrus knowledge related list --concept NAME` shows the concepts near one concept, and `papyrus stories links suggest` uses both hops to rank related content for a story. Search reports a concept index that is empty or missing concepts and the `knowledge-vector-index --action sync` command that rebuilds it, and flags likely duplicates (the same name filed twice). Details: [Suggesting related content](story-reporting.md#suggesting-related-content).

## Public wiki (Beta)

Accepted entities and beats become pages of a public, read-only wiki: `papyrus knowledge wiki sync` makes draft pages, `papyrus knowledge wiki publish` stamps and publishes them. Every page says who last put it in front of readers. See [public-wiki.md](public-wiki.md).

## Topics and taxonomy (Live)

Accepted topics are a versioned tree: a `CategorySet` with parent and child `Category` rows. Editors accept, reject, rename, move, split, merge or ignore proposed changes. How that steering works is in [steering-and-relevance.md](steering-and-relevance.md). The model is described in [how-papyrus-works.md](how-papyrus-works.md).

## Graph and entities (Live)

- `SemanticNode` rows are typed entities and concepts.
- `SemanticRelation` rows are explicit, versioned relations between them, with relation types seeded as `SemanticRelationType` records.
- Graph artifacts are imported and published with the `papyrus system analysis` commands (`src/papyrus_content/analysis_graph.py`).
- **Automated writers never change a concept that exists.** A knowledge run, a graph import or any other machine gets or creates the concept: a missing one is created (create-only), an existing one is left alone, and the associations are written to it either way. A person's edits to a name, description or aliases survive every run. Matching is by kind and a case and white-space insensitive name or alias, and a rejected concept is never revived or linked. The only machine update of an existing concept is a partial update of the numbers derived from the graph (`authorityScore`, `authorityRank`, `acceptedReferenceMentionCount`, `distinctSourceKindCount`, `relationCount`) and the extractor's page answer (`pageAnswer`; an editor's own decision lives in `changeReason` and wins, see [page answer](knowledge-snapshot.md#page-answer)). Three exceptions: a `generated` concept becomes `accepted` when a published Story's front matter names it or when a monitor record names it (never from `rejected`), and the front-matter path records the acceptance mark on a concept it created. The rule lives in `src/papyrus_content/semantic_node_writes.py` and a test fails when another module writes a concept without create-only. Specified in `features_backend/knowledge/knowledge-run-concepts.feature`.
- Ontology enrichment (`src/papyrus_content/ontology_enrichment.py`) is run with the `papyrus knowledge ontology` commands: `check-ready`, `show-status`, `remove-duplicates`, `diagnose`, `rank`, `explain`, `profile`, `associate` and `recompute-authority`.

## Context packs for agents (Live)

`knowledgeQuery` searches accepted references and the graph and returns a context pack for a model: semantic search, lookup by anchor, and budgeted graph expansion. Only accepted references count as evidence. Research and reporting procedures call it as `knowledge_search`. See [internal-knowledge-research.md](internal-knowledge-research.md).

## Concept tags are `tagged_with`

A story or a Reference is tagged with a concept by a `tagged_with` relation (renamed from `related_to` on 2026-11-09; `related_to` stays for two References and for two concepts). Concept statistics, the concept pages, "Linked by editors", the knowledge query, the context packs and the wiki read both names until `papyrus knowledge concepts migrate-tags` has moved the stored rows (the old rows become `superseded`, not deleted). See [Tagging with concepts](story-reporting.md#tagging-with-concepts).

## Trending concepts report (Beta)

A report ranks concepts by popularity, by trend over a time window, or by PageRank, from the mentions in accepted references. It is run from the command line. It is Beta: it is a private analytics report for editors and is not shown to readers.

```bash
# Trending concepts over the last 30 days. Prints the report and writes nothing.
papyrus knowledge signals report-concepts --corpus-key <corpus key> --report-type trending --json
```

The command only prints. It has no `--apply`: Messages come only from people, so a report is never saved as a Message. `papyrus knowledge signals report-trends` behaves the same way.

Options: `--report-type all|popularity|trending|pagerank` (default `all`), `--trend-window-days` (default 30), `--limit` (default 25), `--node-kinds` (default `entity`), `--max-nodes-per-reference`, `--run-id` and `--input` (a fixture file). The report creates no article and no edition item. The command is in `src/papyrus_newsroom/cli.py` and is reached through `papyrus knowledge signals`.

## Knowledge snapshot (Beta)

`papyrus knowledge snapshot write` writes the public, read-only entities, weekly trends and named topic clusters of a site as JSON under `_data/knowledge/`, from the published items, the accepted entities and the clusters a workstation run produced. See [knowledge-snapshot.md](knowledge-snapshot.md).

## Biblicus (Live)

[Biblicus](https://github.com/AnthusAI/Biblicus) is the corpus and analysis engine behind topic modeling and graph extraction. Papyrus calls it only through one process boundary, `src/papyrus_content/biblicus_runner.py`, which runs the `biblicus` command and parses its JSON. Corpora live under the directory named by `BIBLICUS_WORKDIR`. To start a publication from a pile of files, see [new-publication-from-corpus.md](new-publication-from-corpus.md). Version notes: [biblicus-1-14-upgrade.md](biblicus-1-14-upgrade.md).

## Not built yet

These are planned under initiative PPY-428252:

- Public topic pages and public trends (epics PPY-a45fd1 and PPY-964472).
- Entity trends for readers (epic PPY-0331f5): the data is the knowledge snapshot above; the reader-facing pages are still to come. The report above ranks concepts for editors.
