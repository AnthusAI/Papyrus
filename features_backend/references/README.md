# References: how a source enters the newsroom and is curated

A Reference is a source the newsroom has collected: a page, paper, video or PDF. References arrive from monitors, from editors, from readers and from email, are captured, summarised and predicted, and then editors accept, rate, link and search them. These specs describe what each Reference carries and what the newsroom can rely on at every stage.

Documentation: [Reference curation pipeline](../../docs/reference-curation-pipeline.md), [Reference search](../../docs/reference-search.md), [Reference feed indexes](../../docs/reference-feed-indexes.md), [Inbound email submissions](../../docs/inbound-email-submissions.md), [Email reference intake](../../docs/email-reference-intake.md), [Quality ranking](../../docs/quality-ranking.md), [Reference auto section](../../docs/reference-auto-section.md)
Guide: `papyrus guide curate-references`

## A Reference moves through named stages

The lifecycle, how a source is registered and the one identity rule that keeps the same document from becoming two References.

- [The Reference lifecycle is data that agents read](reference-lifecycle.feature)
- [An editor registers a source as a pending Reference](reference-intake.feature)
- [An editor creates a Story from any Reference in one tap](create-story-from-reference.feature)
- [One identity gate for References](reference-identity.feature)
- [The curation commands share one grammar](reference-curation-grammar.feature)
- [A vote is recorded on the Reference, not in a Message](votes-on-the-reference.feature)
- [A person's accept or reject records the neighbourhood it was cast in, once, so relevance can be backtested later without leakage](vote-neighbour-numbers.feature)

## Email and reader submissions

Sources that arrive by email or from a signed-in reader, and how the sender is answered.

- [Email submissions enter the reference discovery queue](email-submission-intake.feature)
- [An email is handled according to what the sender wrote](email-submission-routes.feature)
- [Forwarded newsletters become Reference candidates and are never obeyed](email-submission-extraction.feature)
- [The sender gets one receipt that says what happened](email-submission-receipts.feature)
- [Repeated copies of the same email are one item](email-duplicate-receipts.feature)
- [A PDF sent by email is recognized by the paper it holds](email-pdf-identity.feature)
- [Held email submissions are released or discarded by an editor](email-quarantine.feature)
- [Inbound email has one reader and reports a filing it could not do](no-fallbacks-email-intake.feature)
- [Readers submit a link publicly](reader-submissions.feature)
- [What the map pulled out of a submitted link](reader-submission-extraction.feature)

## Capture: what each Reference holds

Titles, dates, previews, links and text captured when a Reference arrives or changes.

- [A Reference is titled with its page's real title](reference-page-titles.feature)
- [A Reference keeps its source's title and subtitle, and a model writes only what is missing](reference-title-and-subtitle.feature)
- [Every Reference carries the date its source was published](reference-dates.feature)
- [A new Reference gets its link preview when it is created](reference-automatic-previews.feature)
- [Each Reference carries the preview its source page declares](reference-previews.feature)
- [An added Reference gets its preview from its own asynchronous task](reference-preview-on-add.feature)
- [Every video Reference shows its own thumbnail](reference-video-thumbnails.feature)
- [A Reference's medium is read from its address by rule](reference-medium.feature)
- [Every Reference records the links on its page at capture](reference-outbound-links.feature)
- [Every Reference records how much content the newsroom holds](reference-capture-state.feature)
- [A person on a non-cloud connection captures video transcripts](reference-transcript-worker.feature)
- [An agent reads the text captured for a Reference](reference-text-read.feature)
- [A Reference whose text cannot be filtered fails, with no second extractor](no-fallbacks-reference-text.feature)
- [Summarising a corpus skips a Reference without text and reports it](summarize-corpus-skips.feature)
- [A Reference's summary is saved once with its author and inputs](reference-summary.feature)
- [Finishing an attachment upload works on an older backend](attachment-upload-older-backends.feature)

## Preparing a Reference for review

Enrichment, prediction and automatic decisions that run before or instead of an editor.

- [References are curated before an editor reviews them](reference-curation-before-review.feature)
- [A Reference created by hand is enriched before it is predicted](reference-enrichment-on-create.feature)
- [A Reference created without a prediction gets one, requested once](reference-prediction-on-create.feature)
- [The curation preview tries each stage in order](reference-curation-preview.feature)
- [A real curation run queues one assignment for each Reference](reference-curation-queue.feature)
- [A confident prediction nobody voted on is accepted automatically](reference-automatic-acceptance.feature)
- [An acceptance says whether the Cyclotron, a rule or a person made it, in every output](reference-acceptance-shown.feature)
- [An accepted Reference gets its Section automatically when sure enough](reference-auto-section.feature)
- [An accepted Reference is given its Section by its site's own cyclotron, once, woken by the accept, the same way on every site](section-on-accept.feature)
- [A Section is set automatically only when the Reference's closest editor-filed neighbours agree, and the decision is given them as evidence](section-neighbours.feature)
- [A Section set with more placed choices than the engine primes still proves, taught the way the live cyclotron is taught](section-proof-priming-bound.feature)
- [The Section selector describes each Section briefly, so its request fits the engine whatever the editorial guidance weighs](section-selector-short-descriptions.feature)
- [An editor changes only the section of an accepted Reference](reference-set-section.feature)
- [Review cards say what actually happened](review-card.feature)

## Editors decide, rate and link

Accepting, rating and connecting References, and what counts as evidence.

- [A signed-in CLI session decides References as that person](reference-decisions-signed-in-cli.feature)
- [A Reference someone links to something is accepted](linked-reference-acceptance.feature)
- [References are linked to each other and tagged with concepts](reference-links.feature)
- [Editors rate a Reference with stars](reference-stars.feature)
- [A Reference carries one source quality rating](reference-source-quality.feature)
- [Three stars is the minimum for a public page or notification](three-star-floor.feature)
- [The time-bucketed quality ranking is one specified module](quality-ranking.feature)
- [Which References count as evidence](reference-evidence-policy.feature)
- [References the citation graph made are archived until a monitor finds the paper](reference-citation-stubs.feature)
- [A research assignment made in the newsroom is stored as the command stores it](browser-assign-research.feature)

## Finding and listing References

Search, paging and the fields public blocks read.

- [The References page search finds a Reference by words and by meaning](reference-search.feature)
- [The words of every Reference are kept in a small table of their own](reference-word-index.feature)
- [The References page pages through two indexes](reference-feed-keys.feature)
- [A long Reference list loads more as the reader scrolls](reference-list-paging.feature)
- [A Reference carries what a public card needs](reference-public-fields.feature)

## Operations and guardrails

Index-only reads, audits and the mail domain checks for email intake.

- [Commands that touch a few References read through indexes](indexed-reference-reads.feature)
- [References are read by Section and source date](topic-scope-index.feature)
- [Choose the scope: Section or publication, period, sample](topic-scope-dry-run.feature)
- [Topic analysis for a chosen Section and period](topic-analysis.feature)
- [Topics joined to Stories](topics-joined-to-stories.feature)
- [Cluster context for the pending pile](topic-cluster-context.feature)
- [An editor's own session starts a topic analysis and places pending References](topic-signed-in-write.feature)
- [A Reference never stores a NULL for an index key attribute](reference-null-index-keys.feature)
- [Audit the relevance model against editors' decisions](references-audit.feature)
- [A sending domain publishes its DKIM records from Git](dkim-records.feature)
- [Every sending domain publishes DMARC](dmarc-report-record.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [A Reference with no source date is placed by its arrival date](topic-date.feature)
- [The Section decide path asks the engine for the Section selector alone, so a site with many Sections decides within the engine's request budget](section-decide-request-budget.feature)
- [The router sends the Cyclotron only the votes a person cast, decided by the recorded actor kind](router-feedback-by-actor-kind.feature)
- [Reference curation runs on the caller's own sign-in from the command line and from the hosted tools](parity-a03.feature)
- [Reference duplicates, predictions and reviews of curation run on the caller's own sign-in](parity-a04.feature)
- [Retiring citation stubs runs on the caller's own sign-in](parity-a05.feature)
- [A catalog's sources are filed as pending References on the caller's own sign-in from both surfaces](parity-a19.feature)
- [A form submission is marked handled on an editor's or an admin's own sign-in](parity-b07-door.feature)
- [Reference previews are stored through the staff door on the caller's own sign-in](parity-b07-previews.feature)
- [Video thumbnails are captured from the command line and from the hosted tools](parity-b07-thumbnails.feature)
- [Reference titles that are web addresses are repaired on the caller's own sign-in](parity-b07.feature)
<!-- /generated:chapter-features -->
