# Public wiki

A read-only wiki of the entities and topics a publication has accepted. Every page is an ordinary published Item of type `wiki_page` in a wiki section, so the projector gives it a listing page, a sitemap entry, a Markdown twin and an `llms.txt` line like any other page. Counts, trend lines and neighbours are not copied into the page: the page asks for them with knowledge blocks, and they are drawn from the [knowledge snapshot](knowledge-snapshot.md) when the site is projected.

Status: Beta. Public editing, history, discussion and contributor counts are out of scope. A reader can only suggest an edit.

## The rules

- **Nothing is public until it is published.** `wiki sync` writes drafts and never publishes. A page with generated text that nobody accepted has no review stamp, and a publish without a stamp is refused.
- **Honest labels.** Today an AI agent accepts entities and publishes the pages, so a page says `Draft, not yet reviewed. Edited by AI on 2026-10-22`: text an AI edited is a draft until a person reviews it, and never reads as attested. A page a person reviewed says `Reviewed by Ada Reader on 2026-10-22` (or `Reviewed by an editor on 2026-10-22` with no name). A published page that somehow has no valid stamp says `Draft, not yet reviewed`. The footer links the entity data as `Graph JSON`.
- **The node is the source of truth.** The page text comes from the accepted entity. Change the entity (`papyrus knowledge concepts describe`, `rename`), run the sync, publish the revision.
- **No language model runs here.** The sync uses the entity's existing description when it has been accepted (state `reviewed`, or `ai_edited` by the AI editor). A description that is only a draft is left out and reported as a warning. An entity with no usable description gets one factual line: its name, its kind and its other names.

## Set up a site

`projection.json`:

```json
{
  "urls": { "sections": { "wiki": { "label": "Wiki" }, "topics": { "label": "Topics" } } },
  "listings": { "types": ["article", "wiki_page"] },
  "components": { "itemPagesDependOn": ["posts"] },
  "seo": { "jsonLdTypes": { "wiki_page": "WebPage" } },
  "forms": {
    "suggest-edit": {
      "title": "Suggest an edit",
      "endpoint": "https://<id>.lambda-url.us-east-1.on.aws/",
      "submitLabel": "Send suggestion",
      "fields": [
        { "name": "message", "label": "What should change?", "type": "textarea", "required": true },
        { "name": "email", "label": "Your email (optional)", "type": "email" }
      ]
    }
  },
  "wiki": { "suggestForm": "suggest-edit" }
}
```

- `urls.sections.wiki` and `urls.sections.topics` give the entity pages and the topic pages their own sections and listing pages. The section names are the `--section` and `--topics-section` of the sync (defaults `wiki` and `topics`).
- `urls.sections.wiki.pageSize` sets how many wiki pages one listing page shows (default: the site's `listings.pageSize`, 10), like any section: `"wiki": { "label": "Wiki", "pageSize": 48 }`. The listing continues at `/wiki/page/2/` and so on.
- `listings.types` must include `wiki_page`, or the pages exist but no listing, tag page or feed selects them.
- `components.itemPagesDependOn` is needed only when topic pages list items (see "Topic pages"): name the sections they list. An item page re-renders when the entries it depends on change, so a listing in a topic page without it is a build error, not a stale page.
- `seo.jsonLdTypes` is optional; without it a listed type reports `Article` structured data.
- `wiki.types` (default `["wiki_page"]`) is the set of entry types that carry the stamp and the footer. `wiki.dataLink` (default true) turns the link to the entity's JSON on or off. `wiki.suggestForm` names a `forms` entry; without it the footer shows only the update date and the data link.
- The knowledge snapshot must be written for the site (`papyrus knowledge snapshot write`), with `--entity-href '/wiki/{slug}/'` so entity chips link to the pages. `{slug}` is the entity key with `--` folded to `-`, which is the page's slug (`maker--acme-loom` lives at `/wiki/maker-acme-loom/`).
- A site whose hooks replace `main` or `page_body` places the parts itself: `page.wiki_stamp` goes above the text and `page.wiki_footer` below it.

## Commands

All commands act on the backend the CLI is configured for. Both are dry runs until you pass `--apply`.

### `papyrus knowledge wiki sync`

```bash
papyrus knowledge wiki sync [--section wiki] [--vocabulary FILE | --public-kinds a,b] [--tenant ID] [--apply] [--json]
papyrus knowledge wiki sync --beats-category-set <set id> [--topics-section topics] [--subtopic-min-items 30] [--items-per-topic 20] [--topic-sections posts,essays] [--topics-url '/topics/{slug}/'] --apply
papyrus knowledge wiki sync --beats-config web/scoring.json --apply
```

For each accepted entity whose page answer is not no (the extractor's, or an editor's decision against it; an entity with no answer keeps its page: see [page answer](knowledge-snapshot.md#page-answer)) it creates or updates a draft page in the wiki section. The Item id is `item-<section>-<slug>`; the slug is the entity key with `--` folded to `-`. Rejected and merely generated entities get no page.

What happens to a page that already exists:

| Situation | Result |
| --- | --- |
| No page yet | A new draft Item. |
| A draft page whose entity changed | The draft is updated in place. |
| A published page whose entity changed | A pending revision: a new draft version of the same lineage (`<lineage>-v2`), marked current. The live page is untouched until the revision is published. A second change updates that draft rather than adding versions. |
| Nothing changed | Nothing is written. |
| An entity that is no longer accepted, whose kind is no longer public, or whose page answer is now no | A warning, and the page is left as it is (see "Public kinds"). |

The sync removes the `review` stamp from any text it writes, so changed text can never keep the stamp of the text it replaced.

#### Public kinds

A site's graph holds nodes that are not subjects: paper authors, the editorial concepts a comment is filed under, quality ratings, relevance decisions, coverage questions, editorial forms. The wiki publishes only the entity kinds of the site's vocabulary:

- `--vocabulary FILE` (the Biblicus `vocabulary.yml` the extraction uses) or `--public-kinds a,b` names the kinds that get a page. A vocabulary that declares no `entity_kinds` is refused.
- `commentConcept`, `qualityRating`, `relevanceDecision`, `coverageQuestion` and `editorialForm` are never public, even when a vocabulary names them.
- With neither flag every kind is public except those five and `personAuthor`. Paper authors get pages only when the vocabulary names `personAuthor`. A person's name stored without spaces (`AaronCohen`) is shown spaced (`Aaron Cohen`); the entity key is unchanged.
- The knowledge snapshot takes the same `--vocabulary` / `--public-kinds`: it gives no link to an entity without a page and leaves the bookkeeping kinds out of its entities. The cloud knowledge run passes the run state's `config/vocabulary.yml` to the snapshot, the archive and the wiki sync.

**The sync never takes a page down.** A page that was ever public may be indexed by search engines, so a page nothing generates any more (an entity rejected, or a kind that left the vocabulary) is reported as a warning and left as it is, live or draft. There is no `--retire` flag and the cloud run does not retire anything. A page that must disappear is a deliberate act that redirects its address, never a side effect of a daily run. A page an earlier version of the sync marked `retired: true` stays down (`wiki publish --all-drafts` skips a marked page), and the sync clears the mark if the entity becomes eligible again. A page an undo of a run retired (`papyrus knowledge runs undo`) is left down too.

**Tenants.** `wiki sync` and `wiki publish` write Items and PublishedItems, which on a tenant publication carry the tenant (`tenantId`, `tenantSlug` and the tenant-prefixed `typeStatus` and `sectionStatus`) so the publication's renders and console can see them. The tenant is `--tenant`, else `PAPYRUS_TENANT_ID`, else the signed-in site's, as for every command ([multi-tenancy](multi-tenancy.md)). A command that has no tenant refuses to run when the backend's Items belong to one, because what it wrote would be invisible to the publication.

#### Front matter of an entity page

| Field | Meaning |
| --- | --- |
| `title` | The entity name. |
| `entityKey` | The public entity key (`kind--name`). Matches `_data/knowledge/entities/<key>.json`. |
| `kind` | The entity kind. |
| `entityAliases` | Other names, from the node. Named `entityAliases` so it cannot be mistaken for the `aliases` of a directory-sourced item. |
| `beat` | The beat that holds most of the entity's items, when a beat source is given. |
| `related` | Keys of the accepted entities it has an editor-confirmed relation with. |
| `description` | The accepted description, when there is one (used for the page summary). |
| `pin`, `annotations` | Optional, set by an editor and kept by the sync. `annotations: [{date: 2026-09-24, label: Launch}]` marks a week on the trend chart (the first one is used). |
| `superseded_by` | Optional, set by an editor and kept by the sync. See "Stamps". |
| `review`, `updated` | Written by `wiki publish`. See "Stamps". |

**One title per page.** A page's title is its front matter `title` and only that: the body has no `# name` heading. The standard front end draws the title once, as the `<header class="markus-header"><h1>` Markus draws for any page (for a page with blocks, which is every generated wiki page, the projector adds that header itself, `StandardMarkusProjector._with_wiki_title`). A site that draws its own heading takes the header away the same way it does for a Story (`article_body`, or a regex on `markus-header`) and draws `entry.title`. Pages written before this change still have the heading in their body and show the title twice until the next `knowledge wiki sync` (it is a layout-only change, so review stamps stay: see below).

The body of a page of any kind but a Concept is the description (or the factual line), then `::include{kind="block" name="knowledge-entity" key=... part="trend"}`, `part="neighbourhood"` and `part="related"` under a "Related coverage" heading. The Markdown twin keeps those lines as written. The body of a Concept's page (an entity of kind `editor_concept`) is different: see [the index of a Concept page](#the-index-of-a-concept-page).

### The index of a Concept page

A Concept page is an index: the Concept's description, then the Stories tagged with it, then the References tagged with it, then (secondary) the Concepts it is mentioned with and its trend chart. The body the sync writes for an `editor_concept` entity is

```
People staying in charge of what machines decide.

::include{kind="block" name="knowledge-concept-index" key="human-oversight"}

::include{kind="block" name="knowledge-entity" key="human-oversight" part="neighbourhood"}

::include{kind="block" name="knowledge-entity" key="human-oversight" part="trend"}
```

`key` is the page's `entityKey` (the bare slug of an editor Concept). The old "Related coverage" list is gone for Concepts: it was a list of titles and addresses baked into the snapshot when it was built, capped at 12, newest first with no stars, and it went stale when a Story's address or slug changed (see [the knowledge snapshot](knowledge-snapshot.md)). Other kinds keep the body above.

What the block lists, and in what order:

- **Stories.** The published Stories tagged with the Concept: a `tagged_with`, `related_to` or `mentions` relation from the Story to the Concept (the same relations that put the Concept chip on a Story page, so the chip and the index agree). They are read by index with the other Story relations (`papyrus_content/projection/site_relations.py`, `SiteRelations.concept_stories`), never by scanning. A Story that is a draft, unpublished, withdrawn or under the site's [quality floor](quality-floor.md) is not listed. They are ranked as the news index ranks them (the editors' stars inside the rolling bucket, newest first) and drawn as a newspaper front by the `listing` block kind of [Story prominence](standard-site.md#story-prominence-on-index-pages-listingsprominence): an in-window five-star Story leads, an in-window four-star Story is a feature, every other Story is a brief in the side column. **Nothing caps the list**: every related Story is a candidate and the browser shows as many whole briefs as fit; there is no continuation page. A site with no ratings draws the plain card grid a listing include draws. Every Story link is the entry's address from the projector, so on a site that addresses Stories by id it is `/<base>/<id>/<slug>/` with the current slug.
- **References.** The accepted References, above the quality floor, that an editor tagged with the Concept (`tagged_with`, or its legacy name `related_to`; `mentions` is text an extractor found, not an editor's association, and `related_to` between two References is not a tag). The tags are read with one more indexed read per 25 Concepts (`SiteRelations.concept_references`, public Reference keys only); the records shown (title, address, summary, picture) come from the already-public `_data/home-page/references.json`, and the stars from the private ratings the projection puts on those records in memory, so a pending, rejected or below-floor Reference is simply absent and no Reference row or captured text is read. They are ranked and sized by the Reference prominence rule ([home page](home-page.md)). A card links out to its source with the Reference's own summary; the seam `reference_page_path(key)` on the projector (None until the site has public Reference pages) is where a card will link to our own page with a "Read the original" link. A site with no `homePage` setting lists no References.
- **Headings and empty states.** The headings are interface strings, `concept.stories` and `concept.references`, required in every public language of a site that has a wiki section (a missing key is a build error naming the language and the key; there is no English fallback). A section with nothing draws nothing (no heading, no empty box, the [quality floor](quality-floor.md) rule), and a Concept with neither Stories nor References draws no index at all and no sentence about it. The Reference cards show in every language edition in English (a Reference is a source in its own language), under the edition's heading.
- **Language editions.** Each edition draws its own list: `/es/concepts/<slug>/` lists the Spanish translations of the tagged Stories, at their own addresses, and a Story with no translation there is absent.
- **The Markdown twin and `llms-full.txt`** list the same Stories and References as links under the same headings, in the order the page reads them (lead, features, briefs), instead of the include line.
- **Re-rendering.** A new tag, a changed rating, the end of a display window and an edited Story or Reference change what the Concept pages are drawn from, so they are drawn again; an unrelated Story changes nothing.

The block belongs on a wiki page: on any other page it is a build error. Specs: `features_backend/site/concept-page-index.feature`, `features_backend/knowledge/wiki-concept-page-body.feature`.

**A page that cannot be written.** `wiki sync --apply` writes every page it can. A page whose write is refused (typically a create whose id is held by a row the tenant cannot read: an orphan with no tenant, or another tenant's row) is named on stderr with its id as `FAILED`, listed under `failures` in `--json`, and the command exits 1 after the other pages are written. Remove or move the holding row, then run the sync again: it plans only what is still missing. Spec: `features_backend/knowledge/wiki-sync-partial-failure.feature`.

**Moving existing pages to the new body (layout-only changes).** A page that is live and reviewed carries a `review` stamp that attests its words. When the sync finds that only the body template differs (the title, the description and the rest of the front matter are the same), the new version is written as a pending revision that **keeps** the `review` and `updated` of the live page, and the dry run says how many pages are in that case on a line `layout-only: N`. `papyrus knowledge wiki publish --all-drafts --keep-stamps --actor ai --apply` then puts such a revision live **without** replacing its stamp (so "Reviewed by an editor" stays), and stamps every other pending page as `--actor` says. A page whose description changed is not a layout-only change: it has no stamp and is stamped as the command says. `--keep-stamps` goes only with `--all-drafts`; naming a page always re-stamps it.

### Topic pages

With `--beats-category-set` (the accepted root categories of a category set) or `--beats-config` (a `topics` mapping, as for the snapshot), the same command syncs a page per beat into the topics section. A beat page has its category description (when it has one) and a listing of the beat's items:

```
::include{kind="listing" sections="posts" tags="weaving,Weaving" count="20"}
```

The listing selects by front-matter tag: the beat key and the beat name. Items that belong to a beat only through an accepted cluster, and carry neither tag, are counted for the beat but not listed. `--topic-sections` narrows the listing to the sections that hold the articles, and `components.itemPagesDependOn` must name the same sections.

A beat with fewer than 30 published items (`--subtopic-min-items`) shows no subtopic list and gets no subtopic pages. At 30 or more, its accepted child categories that have items each get a page (`<beat>-<subtopic>`, with `topicKind: subtopic` and `parentTopic`), and the beat page lists them under "Subtopics". `--topics-url` is the template of those links; it must match the site's `urls.style` (`/topics/{slug}/` for `directory`, `/topics/{slug}.html` for `html`). Turn topic pages off with `--no-topics`.

Front matter: `title`, `topicKey`, `topicKind` (`beat` or `subtopic`), `parentTopic`, `description`, and the editor-owned `pin`, `annotations`, `superseded_by`.

### `papyrus knowledge wiki publish`

```bash
papyrus knowledge wiki publish --all-drafts --actor ai --apply
papyrus knowledge wiki publish maker-acme-loom --actor human --actor-name "Ada Reader" --apply
papyrus knowledge wiki publish item-wiki-maker-acme-loom --actor human --apply
```

The target is an item id or a slug (`--section` disambiguates), or `--all-drafts`: every wiki page whose current version is not what is live. `--actor ai` says an AI agent edited the page; `--actor human` says a person reviewed it, with `--actor-name` for their name (never an email address). `--on YYYY-MM-DD` sets the date (default today, UTC). The command writes the stamp into the front matter and publishes through the normal publish path, so the usual project and rebuild triggers run (`--no-trigger` skips them).

Naming a page explicitly always re-stamps it, which is how a person takes over from the AI: publish it again with `--actor human`. With `--all-drafts`, `--keep-stamps` leaves the stamp of a draft that carries a valid one and whose words (front matter but for the stamp) are the live page's words: the layout-only revisions of [a Concept page's index](#the-index-of-a-concept-page).

## Stamps

Front matter, written by `wiki publish`:

```yaml
review: {actor: ai, name: null, on: 2026-10-22}
updated: 2026-10-22
```

or `review: {actor: human, name: Ada Reader, on: 2026-10-22}`. The checker is plain code, with no model in it: `publish_item` refuses an Item of type `wiki_page` unless `review.actor` is `ai` or `human`, `review.on` is a date and `review.name` is null or a name without an address (error code `wiki-stamp`). It applies to every publish path of the CLI, not only `wiki publish`. This includes the editors' own concept-wiki items.

On the page, the stamp sits above the text, with a mark as well as words (`✎` AI, `✓` person, `○` unreviewed). The Markdown twin carries the same line.

A superseded page: set `superseded_by: /wiki/new-page/` (a site path or an https URL) in its front matter and publish it again. The page then shows `This page has been superseded. See the replacement page`, linking the replacement, and its twin says so too. The old page stays reachable; nothing is deleted.

## Suggest an edit

When `wiki.suggestForm` is set, the footer of every wiki page shows `Updated <date>`, a link to `/_data/knowledge/entities/<key>.json` (only when the snapshot has that entity), and the form behind a "Suggest an edit" disclosure. The form is a normal public form: it posts to the public form endpoint ([public-forms.md](public-forms.md)) with `?form=suggest-edit` and the page path, and the endpoint stores a private Message. Triage it with `papyrus reviews list-submissions --kind form_submission`. The public page does not change when a suggestion is sent; an editor makes the change on the entity and publishes a revision. Without an endpoint, the form says it is not open yet and cannot be submitted.

## Typical run

```bash
papyrus knowledge runs publish --run-dir ./run --apply        # entities from a workstation run
papyrus knowledge proposals approve concept:maker--acme-loom --revision <revision>
papyrus knowledge concepts describe --key maker--acme-loom --text "..." --reviewed
papyrus knowledge wiki sync --beats-category-set <set id> --topic-sections posts --apply
papyrus knowledge wiki publish --all-drafts --actor ai --apply
papyrus knowledge snapshot write --site-bucket <bucket> --entity-href '/wiki/{slug}/' --reproject
```

Code: `src/papyrus_content/knowledge_wiki/` (sync and commands), `src/papyrus_content/wiki_stamp.py` (the stamp and its checker), `src/papyrus_content/projection/standard/wiki.py` (the stamp, notice and footer on the page). Tests: `procedures/newsroom/tests/test_knowledge_wiki.py`.


Concepts that editors invent by typing a hashtag have the kind `editor_concept`. They are real concepts in the console (Related section, suggestions) but are not published: like paper authors, the wiki publishes the kind only when the site's vocabulary names it. There is no per-concept publish switch yet. No vocabulary or config in this repository names the kind, so no site publishes these pages today.

**Their address has no kind in it.** Every other kind keeps it (`maker-acme-loom`); a concept an editor invented is at its name alone: `containment`, from the name part of its node key (`editor_concept--containment`). The same plain name is its key in the knowledge snapshot, so the page and the snapshot agree. Two concepts cannot share a name part; a collision gets `-2`. If a page that is not that concept's already has the address (written by hand, or generated for another subject), the sync leaves that page as it is, writes nothing for the concept, and warns with both addresses; move or rename one of the two pages and sync again. This check applies to every generated page. An older page for the concept that has the kind in its address (`editor-concept-containment`) is reported, not moved: the address of a published page is locked, so if it was ever published, add its old address to the new page's `aliases` so readers are redirected, then retire it.

**The description.** A page uses a concept's description only once it was accepted (`knowledge concepts describe --text ... --actor human` accepts the words as they are typed; `knowledge concepts accept-description --key ... --actor human` accepts the words already there). Until then the page has the factual line and the sync warns that the description is a draft nobody accepted. An agent signed in as an editor may accept too: who accepted is recorded, an agent's acceptance is marked AI-edited and the page says so. An editor's agent can make a Concept, describe it and give it a page over the connector (`knowledge concepts create`, `describe`, `set-page`, `publish-page`); its description is then marked AI-edited, and the page says so.

A Story's tag of a Concept shows on the live Story page only when this wiki page is published, for every kind of Concept (the Story page reads each published page's `entityKey`, so `organization--google` shows once `/wiki/organization-google/` is live). `stories concepts link` publishes a missing page for an editor Concept unless an editor set it to have none (PPY-e8c509). See [idea context packs](idea-context-packs.md#concepts-an-editor-invents-by-typing-a-hashtag).
