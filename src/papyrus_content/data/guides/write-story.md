# Write and move a Story

Create a Story, save a new version of its text, move it between stages, and show the editor the Story's console link.

### Create a Story
**Lane:** both. **Writes:** yes, immediately (`stories create` has no `--dry-run`).

Before you create a Story for a lead, run `papyrus stories coverage "the lead in your words"` (see Find things, "Check what we already cover") and read the Stories it lists: the Story's first checklist step, `coverage`, records what you found. A lookup that fails with an error is never "no prior coverage".

```sh
papyrus stories create --title "Headline" --section security --stage reporting --summary "One sentence." --reference REFERENCE_ID
```

Prints `stories create created ITEM_ID`, `stories create lineage LINEAGE`, `stories create console ...` rows (show the editor that link: see below) and one `based on` line per Reference, then the reminder of the next procedure step. **Run it once**: each run makes a new Story. `--reference` is the id of the Reference the Story is based on; it is linked as `based_on`. `stories create` no longer opens an Assignment; make one with `papyrus assignments create`. `--stage` is `idea`, `assignment` or `reporting` (default `idea`); `--section` takes a section id, slug or name.

### Set the Story type (post or article)
**Lane:** both. **Writes:** yes, immediately.

```sh
papyrus stories create --title "Headline" --type post --section security --stage reporting --summary "One sentence."
papyrus stories update LINEAGE --version-id <version-id> --revision <revision> --type article
```

`stories create --type TYPE` sets the type at creation; without it the Story gets the site's default type, and the command warns when that is `untyped`, which cannot be published. `stories update` changes the type of a Story that is not published yet; a published Story is refused, because its page address depends on its type. The type is checked against the site's list when the CLI runs from the site checkout (or `PAPYRUS_SITE_STATIC_DIR` is set); otherwise it prints a note that the name was not checked. Check the result with `papyrus stories show LINEAGE` (the `signals` line shows `type`).

### List the versions
**Lane:** both. Read only.

```sh
papyrus stories versions list LINEAGE
```

Prints `stories versions list N state time author reason ITEM_ID` per version, newest first; the last column is the version id (`LINEAGE-vN`) that `stories publish --version-id` takes.

### Pull the stored text
**Lane:** both. Read only: it writes two local files and nothing to the Story.

```sh
papyrus stories export-files --story LINEAGE --body-file body.md --front-matter-file front.yaml  # (command line only)
papyrus stories export-files --story LINEAGE --version 2 --body-file old-body.md --front-matter-file old-front.yaml  # (command line only)
```

Writes the stored body and front matter of the **current** version (the one `stories show` calls current), or with `--version N` of that exact immutable version (`stories versions list` lists the numbers). Edit from these files, never from the live page or its Markdown twin: those have rewritten picture paths and no citation data. The files are exactly what `stories save-revision --body-file --front-matter-file` takes back (on the command line, `--front-matter-file PATH` gives the front matter from a file; elsewhere the text goes in `--front-matter`), and a picture path in them is the stored path, which a save without `--images` keeps. Saving them unchanged still makes a new version (`stories save-revision` never skips a save) whose text equals the one pulled. A Story with no stored front matter gets an empty front matter file. It prints `stories export-files LINEAGE version N ITEM_ID state body FILE front matter FILE` (`--json` prints the same facts as JSON). An unknown Story or version is an error and writes no file. Do not reach into `papyrus_content` internals to read a version.

### Save a version
**Lane:** both; `save-revision-from-files` (command line only, because it reads a folder) needs only your sign-in. **Writes:** yes, immediately (no `--dry-run`).

```sh
papyrus stories save-revision LINEAGE --version-id <version-id> --body-file body.md --reason "First draft"
```

A Story whose text has pictures is saved the same way: the new version keeps a picture row for every stored picture the body and front matter still name, and a save naming a picture the Story does not store is refused with its path and writes nothing. `stories update` works on an illustrated Story too.

Front matter keys: `title`, `dek`, `blurb`, `author` (a human's name, only if a person worked on it, or a pen name where the site's byline policy says so), `drafting: {by: AI}` (without it the byline drops "various bots"), `imageAlt`, `citations:` with a key for every `[@key]` in the body, `image:` for the card picture. Quote date values. The site records the author from your sign-in (the person who signed in, with `via cli`); `save-revision-from-files` on the operator lane records `papyrus-cli`. Neither takes `--author-label`. A figure from `papyrus figures render` (command line only) saved with `stories save-revision-from-files --images` but without its `.dark.png` prints a `figure-light-only` warning; the site's `requireDarkFigures` setting (`papyrus figures design show`) or `PAPYRUS_REQUIRE_DARK_FIGURES=1` refuses it instead (`PAPYRUS_REQUIRE_DARK_FIGURES=0` overrides the setting). `--stage STAGE` or `--advance` (on `save-revision-from-files`) also moves the Story. It also prints the version's measurements and the change from the version before it, and stores them with the version (see "Measure a draft or a story"). It prints `stories save-revision console story URL`: **show the editor that link** (it opens the Story's current version) after every save, before asking for approval (see "Show the editor the console link").

### Cite a source (one syntax)
**Lane:** both (the command line and the hosted tools). Every site cites one way: a `[@key]` marker right after the sentence it supports, the source's CSL-JSON in the front matter `citations:` under that key, and `::citations{format="apa"}` where the References list goes (with none, the list ends the page). A `<Citation data={{...}}/>` or `<CitationsList/>` component, as the earlier Gatsby site wrote them, is not a body syntax: it prints as plain text and leaves References empty, so a save or a publish refuses it and names each one. Convert a Story that holds them:

```
papyrus stories citations convert LINEAGE
papyrus stories citations convert LINEAGE --apply
```

- The first form is a dry run: it prints the body diff and the front matter diff and saves nothing. `--apply` saves the next version of the Story, quoting the version it just read.
- Each component's `data` is read as a plain object literal (never run; keys unquoted or in single or double quotes, `date-parts` arrays, an author as a string or a list of names) and becomes a front matter entry whose key is the first author's family name and the year, such as `zechner2025` (a second work of that author in that year takes `b`). The same address cited twice is one key. Citations that touch become one marker, `[@a; @b]`. `<CitationsList/>` becomes `::citations{format="apa"}`.
- Nothing is converted while any component cannot be read; the refusal names each one.
- Write each author in the shape that says what it is: a person as `{family: Zechner, given: Mario}` (the References entry prints `Zechner, M.`) and an organization as `{literal: UK Parliament}` (printed whole). A plain string such as `"UK Parliament"` has no kind and prints as written, never split into a family name and initials; a save warns about each one. Every site shows a citation as a superscript number linked to its entry in a `References` list, and ends each link that leaves the site (in the list, in the text, on finding cards) with the small external-link icon; you do not add either by hand, and a link you write in Markdown, `[the report](https://other.example/report)`, gets the icon by itself.
- Then run the citation check again (`papyrus guide checks`): it reads the new keys.

### Which blocks a body may use

A body may hold Markus blocks (callouts, cards, diagrams, tabs and the rest), `::image`, `::video`, citations and equations. A block or attribute that does not exist is refused at the save, with the line. `papyrus guide markus-directives` lists every block and its attributes.

### Embed an X post (`::tweet`)
**Lane:** both. Nothing extra to run: the save does the work.

```sh
papyrus stories tweets refresh LINEAGE --post POST_ID_OR_ADDRESS
```

Write the post on a line of its own in the body: `::tweet{url="https://x.com/USER/status/ID"}` (`x.com` or `twitter.com`; tracking parameters are dropped; `url` is the only attribute). Saving the version (every route) fetches the post once from X's public syndication service, stores its snapshot in the version's front matter under `tweets:` keyed by post id (author, text, date, avatar and pictures, rehosted into the site's own media), and the page shows a static card with a "View on X" link and makes no request to X. Do not write the `tweets:` block yourself: pull the front matter with the body and save it back unchanged, and a later version keeps the snapshot without fetching again.

- A bad address or an extra attribute is refused with `tweet-attrs`. A deleted, protected or unreachable post stores nothing: the page shows a plain blockquote with the address and the save warns `tweet-unavailable`. Save again, or run the refresh below, to try again.
- When the site has a connected X account, a save reads through it a post that X's public service refuses, and the whole of a long post. X charges the site for each such read (about one and a half cents at most, once for a saved card, never for a page view), so do not refresh without a reason.
- Without a connected account, a post longer than 280 characters is saved with only its start: X's public service gives no more. The save's `warnings` say `tweet-cut-short` and quote where the card stops. Do not leave a broken quote: take the embed out and link to the post in a sentence. A refresh gives the same text.
- `stories tweets refresh LINEAGE` fetches every embedded post again and saves the next version; `--post` names one by id or address. A failed refetch keeps the snapshot that was good, and nothing is saved when nothing changed. Refresh only when the post changed on X.
- Cite the post as `[@tweet-ID]` (the id is the number ending the address) with no entry in the front matter `citations`: the fact check reads the snapshot's text, never X, so a quote has to match the snapshot (see "Fact-check the citations" in `papyrus guide checks`).
- The post's text stays in its original language on every translation; only "View on X" is translated.

### The dek is stored as the Item's `deck`
The story's dek is the front matter key **`dek`** (the canonical spelling; write it in every new version). Saving a version derives the Item's `deck` column, which feeds, the newsroom context pack, announcements, reference curation, boards and the published row read, from the front matter with one rule: `dek`, else `deck`, `standfirst`, `description` (the first that is not blank). Never write the column on its own, and do not put two of those keys in one story's front matter. A story saved before this rule can carry an older `deck`: `papyrus stories backfill-decks` (command line only) re-derives it (see "Bring every `deck` to the story's dek").

### Write the dek and the blurb differently
The `dek` and the `blurb` are **intentionally different** fields. Write both, and never copy one into the other.

- **`blurb`**: a short summary for index pages and cards. It appears out of context, so it must **stand alone**: a reader who has not seen the headline or the article should still understand it.
- **`dek`** (the subtitle): read on the article page **as part of the article**, under the headline and above the opening paragraph. It must read smoothly with the headline and the opening, and must not repeat either.

Before and after, for a Story headed "Board refuses the merger":

```yaml
# Wrong: one sentence pasted into both fields
dek: The board of Acme Corp refused the merger with Beta Ltd on Tuesday.
blurb: The board of Acme Corp refused the merger with Beta Ltd on Tuesday.

# Right: the blurb stands alone, the dek continues from the headline
dek: Directors said the price undervalued the company, and a second offer is already being discussed.
blurb: Acme Corp's board refused Beta Ltd's merger offer on Tuesday, saying the price undervalued the company.
```

The dek leaves out "Acme Corp's board" because the headline has just said it; the blurb needs it because it may be the only text a reader sees.

**A difference between the dek and the blurb is expected. A reviewer or proofreader must not report it as an inconsistency or an error.** The one defect is an identical copy: `papyrus stories check-lenses` (command line only) raises a concern on check P2 when the dek and the blurb are word for word the same.

### Move a Story on the board
**Lane:** both.

```sh
papyrus stories set-stage LINEAGE --version-id <version-id> --revision <revision> --stage review --reason "Development is done"
papyrus stories update LINEAGE --version-id <version-id> --revision <revision> --slug real-address
```

`--stage review` is refused while a development step (research, outline, draft, copy edit, illustration) is open; the checklist says which. `--stage published` changes only the board stage and prints a warning: **no page is published**. A Story with a placeholder slug such as `draft-security-47ecad5db5f6b10b` is refused at publish until `stories update --slug` gives it a real address.

**A published Story's slug.** On a site that addresses its Stories by slug a slug cannot change once the Story is published (`stories update` saves a new draft; its address moves only when that draft is published, and the old address stops working). On a site whose `projection.json` sets `urls.storyAddress` to `"id"` the public address is `/<base>/<id>/<slug>/` and the id alone selects the Story, so the slug can change at any time: no `--force` and no alias is needed, the old slug still serves the Story, and publishing the new version shows the new slug in the address and the canonical link.

### Show a person the draft on the site before it is published
**Lane:** both. Read only.

A person who needs to see a Story as readers will see it (same template, cover, figures and citations) gets its **preview link**. This is how to show a draft to someone: never publish a Story just to look at it, and never publish early to share it.

```sh
papyrus stories preview link LINEAGE               # first draft, or live address if already published
papyrus stories preview link LINEAGE --version 3   # a private review of saved pending version 3
```

The exact version form requires a signed-in editor to view. It never substitutes the live address.

Without `--version`, a first-draft link prints `stories preview-link LINEAGE draft-preview ADDRESS` and a note. The address is the Story's own id address on the public site, drawn as it would publish with a large DRAFT across it, marked noindex and left out of every sitemap, feed, search, announcement and email. **Anyone who has the address can read the draft**, so send it only to the people who should see it. When the Story is published the same address is the live page. The state is `published` (the Story is live; the address is its page), or `unavailable` with the reason and no address: the site addresses Stories by slug, or the Story is spiked or retired. A saved revision shows on the preview within moments, with no republish. `papyrus stories preview show LINEAGE` draws the same draft inside the Papyrus app instead. A visitor can also add `?drafts` to a listing page to see the drafts in the list (on by default; a site that wants its drafts private turns it off with `urls.draftIndex: false`). Then set the time with `papyrus stories schedule` (see `papyrus guide publish`).

### Show the editor the console link (required)
**Lane:** both. The console address must be known. Read only.

**This is a required step.** Whenever you create a Story, save a version of one, or materially change one (or file or curate a Reference or Concept) for the editor, show the editor the console link to that item before you ask for anything, and certainly before you ask to publish. They review the draft in the web console, not on a production page.

```sh
papyrus stories save-revision LINEAGE --version-id <version-id> --body-file body.md --reason "First draft"
# prints: stories  save-revision  console  story          https://.../stories/0a1b2c3d              (the current version, with the checklist)
#         stories  save-revision  console  story-version  https://.../stories/0a1b2c3d/versions/3   (exactly the version you saved)
papyrus links --story LINEAGE --version 3 --reference REFERENCE_ID --concept "Concept name"
```

Tell the editor, for example: `Draft v3 is ready to review: <story link> (built from the saved version id; I have not opened it).` Rules:

- Give the `story` link: it is the Story's public id (`/stories/<id>`, claimed when the Story was created), so it opens the current version whatever it is when the editor follows it, and it survives slug edits. Give the `story-version` link (the exact version number) only to mean that one version; its page says when a newer version exists.
- `stories create`, `stories save-revision` and `stories show` print the rows; `references show` prints a `console:` line. For a Concept, an Assignment or a review item run `papyrus links` (command line only) (`--concept`, `--assignment`, `--review`). Every id is checked against the site first.
- If the row says `unavailable`, the site has not published its console address: say so, and ask for it; pass it with `--console-url` or `PAPYRUS_CONSOLE_URL`. Never guess an address, and never write a link by hand.
- Say honestly whether you opened the link. A link built from an id is not a link you tested.
- The checklist has no address of its own: it is a panel of the Story's page. Addresses, and what each does with a wrong id: `docs/console-links.md`.
