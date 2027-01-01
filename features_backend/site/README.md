# The published site: projection, pages, home page and addresses

A Papyrus site is a projection of its published content: static pages written to a bucket and served from the edge. This area covers how pages are built and kept current, the standard front end, the Markdown twins agents read, how Stories are addressed, the home page and its lists, and how an editor refreshes or inspects a page. Editors, agents and site owners rely on a page matching the stored record, and on a change touching only the pages it affects.

Documentation: [Site hosting](../../docs/site-hosting.md), [Building a Papyrus static site](../../docs/building-a-papyrus-static-site.md), [Agent-readable sites](../../docs/agent-readable-sites.md), [Story public ids](../../docs/story-public-ids.md), [Markus content markup](../../docs/markus-content-markup.md), [Site copy](../../docs/site-copy.md)

## A site is a projection of its published content

The core idea: publishing writes pages, and the same pages come out whether you project everything or one edit.

- [Static projection of published content](projection.feature)
- [Publishing through the content actions projects the site](projection-publish.feature)
- [Incremental projection of a single edit](projection-incremental.feature)
- [Public JSON files for static sites](projection-public-data.feature)
- [A story's summary reaches the public site whichever field holds it](projection-story-summary.feature)
- [Publishing a Story starts a rebuild of the reader site](rebuild-on-publish.feature)
- [A built site is uploaded to the private staging preview](preview-upload.feature)

## The standard front end

What a site gets from Papyrus once it declares a site object, and how it is configured.

- [The standard Markus front end](standard-frontend.feature)
- [A shared-tier site is described by a SiteConfig, never by code](site-config-schema.feature)
- [A site's settings, brand and navigation are versioned documents](site-documents.feature)
- [Images and citations are on for every site](images-citations-default.feature)
- [Every directive the renderer accepts is described in the Markus directive reference](markus-directive-reference.feature)
- [A site's type decides where its Stories are published](urls-by-type.feature)
- [A site moves its published Stories in some sections to a new Story type, in place, without moving a page](story-type-migration.feature)
- [A site settings file turns each section into a front page](section-fronts.feature)
- [A listing can show just one Story type](standard-listing-story-types.feature)
- [A Story saved with a newsroom section's whole id lists in that section](section-id-topic.feature)
- [A standard site projected under a base path](projection-base-path.feature)
- [Images and media of a site projected under a base path](projection-base-path-images.feature)
- [A Story page of an id site names its pictures by root-absolute URLs](id-page-assets.feature)

## Story content on the page

How authors write bodies and what readers see in them.

- [Saving a Story derives its body from the Markus source](markus-derive.feature)
- [Importing a Markus content directory into the CMS](markus-import.feature)
- [Stories are exported as the input of the static site build](markus-export.feature)
- [Authors are names, however the front matter writes them](structured-authors.feature)
- [A site's byline hook gives the page and its twin the same byline](byline-hook.feature)
- [A site can say an item has no byline](empty-byline.feature)
- [A story can embed a video as the provider's own player](video-embed.feature)
- [Equations written as TeX become MathML](story-math.feature)
- [Mermaid diagrams render on every standard site](mermaid-diagrams.feature)
- [Images with a dark variant](image-dark-variant.feature)
- [A publication names its own image types](image-types.feature)
- [Image renditions are made once at media upload](renditions.feature)
- [Cards show the same picture as the article page](card-rendition-images.feature)
- [A card shows the Night picture when its figure has a Day and Night pair](standard-card-night-image.feature)
- [A generated image has no credit line](generated-image-credit.feature)
- [A cited Story never links to a missing source list, and a site chooses how sources are linked](citation-links.feature)
- [A page keeps readers on the site: citations, concepts and related Stories](surfable-site.feature)
- [A Concept page indexes the Stories and References filed under it](concept-page-index.feature)

## Markdown twins and page actions

The Markdown copy of a page that agents read, and the buttons readers use.

- [Agent twins carry Markus source](markus-twins.feature)
- [The Markdown twin of an authored page says what the page shows](page-twins.feature)
- [Authored pages and twins are agent-readable](agent-readable-pages.feature)
- [Page actions on every page of a site that asks for them](page-actions-everywhere.feature)
- [Article pages share one set of page actions](page-actions-icons.feature)

## Story addresses and dates

Where a Story lives, how a slug can change, and what happens to old addresses.

- [A site can address its Stories by a stable id](story-id-addresses.feature)
- [Review a first draft at its id address, or a pending change to a live Story in a private preview](draft-previews.feature)
- [The viewer-request function routes a slug address to its id page](edge-id-routes.feature)
- [Check that every Story is served at its id address](verify-addresses.feature)
- [A slug can change at any time and nothing grows](story-id-address-editable-slugs.feature)
- [Every link to a Story names its current slug and survives a slug change](story-id-links.feature)
- [Papyrus implements no redirect mechanism](no-redirect-mechanism.feature)
- [Retire a story: its page comes down and its address answers not found](stories-retire.feature)
- [A Story keeps the date it was first published](story-published-dates.feature)
- [The backfill moves older Stories to the new dates and invents nothing](story-published-dates-backfill.feature)

## Ranking and prominence on index pages

How editors' stars decide the order and the size of what an index page shows.

- [Published Stories rank by recency bucket and then by private stars](standard-story-star-ranking.feature)
- [Star ratings set prominence and display window](story-prominence.feature)
- [Index pages draw prominent Stories larger for their display window](story-prominence-pages.feature)
- [A block that features a Story is drawn as a newspaper front](standard-newspaper-fronts.feature)
- [A list of References draws highly rated ones larger](reference-prominence.feature)

## The home page and its lists

The public data file of curation and the blocks that place References and Message threads on pages.

- [The home-page snapshot publishes accepted and recommended References as public JSON](home-page-snapshot.feature)
- [A page places Reference cards with an include](home-page-references.feature)
- [References includes can say none of, and several sections, with paging](home-page-references-filters.feature)
- [References includes can leave out References below a minimum rating](home-page-references-min-stars.feature)
- [A list of accepted References shows each editor's stars](home-page-reference-stars.feature)
- [Human ratings shape what the home page features](home-page-human-ratings.feature)
- [A home page is built from small groups that are best first, full and never repeat](home-page-groups.feature)
- [A page lists the site's public Message threads](home-page-threads.feature)
- [Every public Message thread gets its own read-only page](forum-thread-pages.feature)
- [The home-page stylesheet is linked only where it is used](home-page-stylesheet.feature)
- [Curation changes reach the home-page pages by themselves, in one debounced run](home-page-freshness.feature)
- [One changed Reference costs a fixed number of requests](home-page-incremental.feature)
- [A Reference change re-projects exactly the list pages that show it](home-page-list-page-freshness.feature)
- [Opening a Reference with links does not read the site's whole graph](related-links-requests.feature)

## Refreshing and inspecting pages

How an editor makes a page current now, and how to see where it is behind.

- [Editors refresh pages at the edge on demand](page-refresh.feature)
- [Signed-in editors refresh pages without AWS credentials](page-refresh-editor-lane.feature)
- [A page re-render reports how it really ended](rerender-jobs.feature)
- [The connector starts a page re-render and says how it ended](page-refresh-connector.feature)
- [Linking stories re-renders the affected pages without purging the edge](link-rerender.feature)
- [A Reference with an identifying address is withheld, never a failed deploy render](withheld-reference-deploy-render.feature)
- [Publishing purges exactly the pages it wrote, by default](targeted-invalidation.feature)
- [A Pretext publish purges the CloudFront copies of revalidated pages](pretext-edge-invalidation.feature)
- [An editor or agent can find out exactly what is wrong with a page](page-inspect.feature)

## Story history and provenance

What readers and editors can trace about a published Story.

- [A reader can inspect a story's public provenance](story-spimes.feature)
- [A headline picture change shows both pictures in the story history](spime-headline-image.feature)
- [Published story history is scoped to its publication and version lineage](spime-source.feature)
- [A private story timeline follows its committed newsroom records](spime-editorial-sources.feature)
- [An editor can trace ratings without changing a published article's history](spime-ratings.feature)

## Today

The editor's daily page.

- [Today puts first what only a person can move](today-attention.feature)
- [Today says what the system did, what it left alone and what it cost](today-view.feature)

## Operations and guardrails

Serialising projections, refusing wrong deletions, and one-time conversions and copies.

- [One projection of a publication at a time](projection-lease.feature)
- [Projection refuses deletions that look like a wrong site configuration](projection-deletion-guard.feature)
- [A reconcile never deletes the pages a plugin projects](projection-reconcile-plugin-pages.feature)
- [Copying one site's backend data into another site's backend](site-copy.feature)
- [Converting legacy body paragraphs to Markus](convert-bodies.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [Every link that leaves the site ends with the same external-link icon](external-link-icon.feature)
- [A site gets prominence tier cards from its home.md includes alone](standard-tier-cards.feature)
- [A site gets the Machines on Machines index page layout from its page files and theme](standard-front-layout.feature)
- [An article whose earlier version embedded an X post still publishes](story-history-embedded-post.feature)
- [The site settings an admin changes run on the caller's own sign-in from the command line and the hosted tools](parity-a16.feature)
- [Pages are rebuilt, brought up to date and inspected on the caller's own sign-in](parity-b03.feature)
- [Builds and Markus files run on the caller's own sign-in](parity-b08.feature)
- [A page tells machines when its Story was last changed](page-modified-times.feature)
<!-- /generated:chapter-features -->
