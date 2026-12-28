# Knowledge: the publication's wiki of concepts and links

The knowledge graph holds a publication's concepts, the tags that attach them to Stories and References, and the links suggested between them. Editors curate it, agents tag with it, and a weekly run keeps it current from the publication's sources. Automated runs propose and never overwrite what a person has edited.

Documentation: [Knowledge base](../../docs/knowledge-base.md), [Knowledge components](../../docs/knowledge-components.md), [Knowledge snapshot](../../docs/knowledge-snapshot.md), [Knowledge cloud run](../../docs/knowledge-cloud-run.md), [Public wiki](../../docs/public-wiki.md), [Link exploration](../../docs/link-exploration.md), [Names in several languages](../../docs/multilingual-labels.md)
Guide: `papyrus guide curate-knowledge`

## The weekly run builds the map

The scheduled run turns a site's sources into a knowledge snapshot, and any site can run it from configuration.

- [The scheduled cloud knowledge run](knowledge-cloud-run.feature)
- [Any site can run the knowledge run from configuration alone](knowledge-run-any-site.feature)
- [Run settings are committed, reviewed and deployed](knowledge-run-committed-settings.feature)
- [Accepted References alone can build a site's knowledge map](knowledge-accepted-reference-documents.feature)
- [References with extracted text are documents of the run](knowledge-reference-documents.feature)
- [Monitor records count in the map as data](knowledge-monitor-records.feature)
- [Routed monitor records count on any site](knowledge-routed-records.feature)

## Entities are found, merged and judged

The extractor proposes names from the texts, and the run decides which are real, which are one thing, and which deserve a page.

- [A model decides which names are real, what kind, and whether they get a page](knowledge-entity-extraction.feature)
- [Common words are not proposed as concepts](knowledge-candidate-filter.feature)
- [One entity for one thing, however the sources spell it](knowledge-entity-duplicates.feature)
- [A model is its own kind of entity](knowledge-model-kind.feature)
- [Concepts have a public page only when the page answer is yes](knowledge-concept-page-answer.feature)
- [The AI review accepts a concept only on evidence](knowledge-ai-review-evidence-and-budget.feature)
- [A rejected name never collects links again](knowledge-rejected-names.feature)
- [Automated runs never change a concept that already exists](knowledge-run-concepts.feature)

## Concepts have names, aliases and hashtags

A concept keeps one identity, found by any of its names, in any language that needs one.

- [A concept is found by its name with one index query](concept-names.feature)
- [A concept has a hashtag people can type and read](concept-hashtags.feature)
- [An alias can be taken off a concept](concept-alias-remove.feature)
- [A concept an editor invents by typing its hashtag is real everywhere](editor-concepts.feature)
- [A concept is named in a language only when a page needs the name](concept-label-triggers.feature)
- [Sections and concepts are named in each language by a checked translation](entity-label-translation.feature)

## Tags and section concepts connect content to the wiki

Editors and agents tag Stories and References, and a section lists concepts its agents should know.

- [An editor or agent tags a story or Reference with an existing concept](concept-tags.feature)
- [A tagged story or Reference appears on the concept's page](knowledge-snapshot-concept-tags.feature)
- [An editor lists the concepts a section should be aware of](section-concepts.feature)
- [Proposals, Concepts and sections on the papyrus grammar](knowledge-curation-grammar.feature)

## Related content is suggested

Suggestions start from vectors and concepts, and a person or a model judges them.

- [Every accepted concept has a concept card vector](concept-card-vectors.feature)
- [Pending References are in the vector index as context, never shown to readers](pending-reference-vectors.feature)
- [An item's own text is enough to find its associations](suggest-associations.feature)
- [A person or model judges a short ranked list computed from the story's concepts](suggest-links.feature)
- [A Reference gets one related-items check, never repeated on a schedule](suggest-once.feature)
- [An editor's link explanation is findable in the knowledge base](link-explanation-vectors.feature)
- [An editor's link explanation is meaning the idea writer reads](link-explanations-in-packs.feature)
- [Links are explored through trackers, and search finds the page when the link will not](link-exploration.feature)
- [A knowledge query reads text a person or agent captured for a Reference](knowledge-query-captured-text.feature)
- [Semantic search finds its OpenAI key at the shared path](knowledge-query-shared-key.feature)
- [The knowledge-query function ships tiktoken and its encoding](knowledge-query-bundle-tiktoken.feature)

## What the public wiki shows

- [The public wiki publishes the subjects of a publication and nothing else](knowledge-wiki-public-kinds.feature)
- [A Concept page's body is its index, and a layout-only change keeps its review](wiki-concept-page-body.feature)
- [One wiki page that cannot be written does not stop the others](wiki-sync-partial-failure.feature)
- [Knowledge beat styling and knowledge directory precedence](knowledge-polish.feature)

## History, cost and undo

Runs are archived, priced, previewable and reversible.

- [Every week's snapshot is archived with cluster identity](knowledge-archive.feature)
- [The snapshot keeps a weekly history of its clusters](knowledge-cluster-history.feature)
- [What the cloud knowledge run costs](knowledge-run-cost.feature)
- [A run shows a person its bulk writes before they go live](knowledge-run-preview.feature)
- [A run can be taken back as one step](knowledge-run-undo.feature)
- [The weekly run can write about items a site's monitors found](knowledge-run-monitor-stories.feature)

## Cleanup

- [Suggestions to nodes that are not concepts are listed and retired](junk-concept-suggestions.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [An agent working for an editor makes a Concept, gives it a page and sees its tag on the live Story page, all over the connector](concept-management-connector.feature)
- [A new Concept is checked for near-duplicates from the indexes](concept-fuzzy-duplicates.feature)
- [Concept curation runs on the caller's own sign-in from the command line and the connector](parity-a06.feature)
- [The section seed and doctrine verbs run on the caller's own sign-in from both surfaces](parity-a07.feature)
- [Topic sets as drafts run on the caller's own sign-in from the command line and the connector](parity-a13.feature)
- [The graph artifact reads and the classifier example export run on the caller's own sign-in from both surfaces](parity-a17.feature)
- [Editors see what the knowledge runs cost on their own sign-in](parity-b05-runs.feature)
- [An admin moves a corpus to and from the site's storage on their own sign-in](parity-b09-corpora.feature)
- [An admin publishes a workstation run on their own sign-in](parity-b09.feature)
- [An admin starts the site's knowledge run on their own sign-in](parity-knowledge-run-start.feature)
<!-- /generated:chapter-features -->
