# Console links: hand the editor the item you worked on

When an agent works on a Story, Reference, Concept or Assignment for an editor, the last thing it says is a link that opens
exactly that item in the newsroom console. Never describe where to click; print the link.

```bash
papyrus links --story LINEAGE|SLUG [--version N|VERSION_ID] [--reference REFERENCE_ID|LINEAGE] [--concept NAME|NODEKEY] \
              [--assignment ID] [--review ID] [--console-url URL] [--json]
```

`links` is read only. It checks each id against the site first (an id that does not exist is an error, never a dead link) and prints
`links<TAB>kind<TAB>url<TAB>note` rows, or JSON with `--json`. These commands also print a `console` row for the item they just wrote
or read, so you rarely need `links` by itself:

| Command | Row it adds |
| --- | --- |
| `stories create` | `stories create console story <url>`: the Story's link, `/stories/<public id>` |
| `stories save-revision` | the Story's link, then `story-version`: the version just saved |
| `stories show` | the Story's link |
| `references show` | `console: <url>` of the Reference |

Say the links in your final report. A Story gets its `story` link: `/stories/<public id>`, the same eight hex characters as its
public address, claimed when the Story was created (Ryan, 2026-12-11). It opens the current version whatever it is when the link is
followed, with the checklist and stars, and survives slug edits. Give a `story-version` link only to mean one exact version.

A console address works as a Story argument too: `papyrus stories show https://.../newsroom/stories/<public id>/versions/3` reads version 3. Any Story command takes a public id or a public address the same way (docs/story-public-ids.md, "Opening a Story by its address or public id").

## Required step for agents

**Required step: show the editor the console link.** Whenever you create a Story, save a version of one, or materially change one (or file or curate a Reference or Concept) for the editor, show the editor the console link to that item before you ask for anything, and certainly before you ask to publish. They review the draft in the web console, not on a production page. Use the `console` row that `stories create`, `stories save-revision` and `stories show` print, or `papyrus links ...`. Give the `story` row (the current version); use the `story-version` row only to mean that one version. If the row says `unavailable`, or you have not opened the link, say so plainly; never guess an address or call a link tested when it was not.

Copy-paste, after a save:

```bash
papyrus stories save-revision LINEAGE --version-id <version-id> --body-file draft.md --reason "what changed" --author-label "AI"
# prints: stories<TAB>save-revision<TAB>console<TAB>story<TAB>https://.../stories/<PUBLIC ID>
#         stories<TAB>save-revision<TAB>console<TAB>story-version<TAB>https://.../stories/<PUBLIC ID>/versions/3
# Tell the editor: "Draft v3 is ready to review: https://.../stories/<PUBLIC ID> (it opens the current version; not opened by me)."
papyrus links --concept "Voice cloning" --reference REFERENCE_ID   # for other items you filed or curated
```

## Where the console is

The CLI never guesses the console address. It takes the first of: `--console-url`, `PAPYRUS_CONSOLE_URL`, then `console_url` from the
signed-in site's public site file (`/.well-known/papyrus-site.json`, written by `lib/cli-site-document.ts` from `PAPYRUS_CONSOLE_ORIGIN`,
else `PAPYRUS_SITE_ORIGIN`, plus the brand's `newsroomBasePath`). A site that does not publish it yet (it runs an older release) fails with
a message that says so. Until then pass `--console-url https://newsroom.<site>/newsroom`. Console-only hosts (anth.us, Pilobolus) serve the
console at the root of their host, so their address has no `/newsroom`: use the published one, not a typed one. One definition builds every
address: `src/papyrus_content/console_links.py`.

## The routes

`BASE` is the console address above (for example `https://newsroom.machines-on-machines.anth.us/newsroom`).

| Item | Address | Needs | Wrong id | Not signed in |
| --- | --- | --- | --- | --- |
| Story, its current version | `BASE/stories/<public id>` | the Story's public id (eight hex characters; `stories show` prints the link) | "No Story has the id ..." | Editor sign-in gate; sign-in returns to this page |
| Story translation, its current version | `BASE/stories/<public id>/<language>` | the group's public id and the language code (`es-419`) | "No ... translation of this Story" | Editor sign-in gate |
| Story, one exact version | `BASE/stories/<public id>/versions/<n>` (a translation: `.../<language>/versions/<n>`) | the version number | "This Story has no version n" | Editor sign-in gate |
| Story checklist | same as the Story | | | The checklist is a panel of the Story's page; it has no address of its own |
| Reference | `BASE/references/<lineage id>` | the lineage id (`reference-...`), not the `-v1` record id | "Reference not found: <id>" | Editor sign-in gate |
| Concept | `BASE/concepts?node=<lineage id>` | query `node` (a concept's lineage id, `semantic-node-...`) | "That concept page was not found." | Editor sign-in gate |
| Assignment | `BASE/assignments/<assignment id>` | the Assignment id | The assignments page opens with nothing selected, silently | Editor sign-in gate |
| Review item (Notification Center) | `BASE/needs-me/<item id>` | a review request id (`rr-...`), or a Reference lineage id waiting for a decision | "The item in this link is not waiting for you any more" | Editor sign-in gate |

Notes the table cannot hold:

- **Unpublished drafts work.** A Story claims its public id when it is created, so a draft has its link from its first day. The page
  resolves the id through the claim row (`PublicIdClaim`), then opens the newest version of the Story's lineage. A version link keeps
  showing that version after a newer one is saved, and says so with a link to the current one.
- **No slug and no item id.** The link never carries the slug or the lineage id (which embeds the first title), so editing either breaks
  nothing. A Story created before claims existed has a link once `papyrus system content backfill-public-id-claims` has run on the site.
- **The old forms** (`BASE/articles/<version id>` and the board's `?open=contentItem:<lineage id>`) are no longer printed by anything. The board's own form is what the address bar holds while a Story is open on the board, and it can be shared: it opens that Story's panel whatever its age or stage, and says so when no such Story exists.
  They still open, because review requests and messages sent before 2026-12-11 carry them; removing them is Ryan's call (no alias, no redirect).
- **Concept: use `?node=`.** `BASE/concepts/<id>` is what the page writes to the address bar while you click around, but a fresh load of it
  shows the concept index (the server reads that segment as a topic category). Only `?node=` opens the concept page on a first load.
- **A console-only host** (`newsroomBasePath` of `""`) has no `/newsroom` in any address, and `/newsroom/...` on it redirects to the public site.
- **No sign-in is passed in a link.** An editor who is not signed in sees the sign-in control on the same page and returns to it afterwards.

## Not built yet

- A route for one Concept that survives a fresh load at `/concepts/<id>`.
- An MCP `links` tool: the MCP layer does not share the CLI's command definitions, so adding one would be a second copy.

Kanbus tasks track these.
