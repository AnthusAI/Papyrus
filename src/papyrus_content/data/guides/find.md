# Find things

Search, list and read References, Stories, concepts and the other records of the newsroom, and get the console link of any of them.

### Open a Story from its link or public id
**Lane:** editor. Read only.

```sh
papyrus stories show https://site.example/articles/0b7f8be0/
papyrus stories show 0b7f8be0
papyrus stories search https://site.example/articles/0b7f8be0/the-slug/
```

A person who gives you a link to a Story means that Story. Pass the link straight in, wherever a command takes a Story `<id>`, reads and writes alike (the second Story of `stories related link --to` too). Accepted: the Story's eight-character public id; its public page address with or without the slug, a language prefix, a query or a trailing slash; the older slug-only address of a Story published before its site switched to id addresses; and a newsroom console address (`/stories/<public id>`, with a language or `/versions/N`). An address on another site's host is refused and says which site. `stories show`, `list` and `search` print the public id and the public address beside the lineage id. A write still needs the `--version-id` and `--revision` that `stories show` prints. If the answer says no Story has that public id, the Story may have been made before public ids were recorded; say so, and an operator can run `papyrus --auth iam system content backfill-public-id-claims` (command line only).

### Search and list References
**Lane:** editor. Read only.

```sh
papyrus references search agent memory --limit 10
papyrus references search "plate reader" --status pending --min-prediction 0.5 --since 7d
papyrus references list --status pending --limit 10
papyrus references list --sort prediction --limit 10 --next-token TOKEN_FROM_PREVIOUS_PAGE
papyrus references show REFERENCE_ID
```

`list` reads the table indexes and needs no search document: newest arrival first, `--status` for one status, `--sort prediction` for the pending References the Cyclotron rates likeliest first, and `--since` (not with `--sort prediction`); a flag no index serves is refused and points to `search`. `search` reads the site's search document and ranks best first: star ratings, the Cyclotron's predicted accept probability and freshness count together, and References rated 1 or 2 stars come after unrated ones. `--sort` is `quality` (default), `recent`, `stars` or `prediction`. `search` needs every word and says whether each hit matched in the `title` or the `text`. Filters: `--status pending|accepted|rejected`, `--section`, `--min-stars`, `--min-prediction` (0 to 1), `--since` (a date such as `2026-12-01`, or `7d`, `36h`, `2w`). Each line is stars, status, prediction, date, title, lineage id and address; the last line is `total N` and, while more remain, `more: add --next-token T`. `--json` prints every field, including `id` and `updatedAt`, which are the `--version-id` and `--revision` that `approve`, `reject` and `set-rating` quote. If the site answers that search is not built, an operator runs `papyrus --auth iam system search-document rebuild --write` (command line only). Search by meaning is not part of this command yet. `show` takes the record id (`...-v1`) or the lineage id.

### Read a Reference's captured text
**Lane:** both. Read only.

```sh
papyrus references text show REFERENCE_ID --length 5000
papyrus references text show REFERENCE_ID --offset 5000 --length 5000
papyrus references text show REFERENCE_ID --json
```

Prints `reference`, `url`, `source` (how it was captured, or `edited by editor`), `captured-at`, `total-characters`, `offset` and `returned`, `truncated`, any `note:` completeness warnings, `next: --offset N` (or `end of text`), then `---` and the text slice. **Read the captured text instead of fetching the page again.** The default slice is 20000 characters and `--length` takes 1 to 50000; read on with the `next:` offset. `--json` prints the same facts with `text`, `nextOffset` and `flags`. `truncated: yes` means the capture itself was cut: the reader takes about 400 KB of a page's HTML (PDFs up to 8 MB, a larger one fails as `too_large`), so a very long filing or a script-heavy page can arrive incomplete. When it is `yes`, or a `note:` says the text stops mid-sentence, do not rely on the end of the text: use the SEC JSON endpoints below, or ask for the page to be pasted. `No captured text is stored` means nothing was captured (a block page, a 403, or the router has not run yet: wait about five minutes after filing).

### List, search and read Stories
**Lane:** editor. Read only.

```sh
papyrus stories list --stage reporting --since 7d --limit 10
papyrus stories list --type post --status published
papyrus stories search "school board" --type post --min-stars 3 --sort recent
papyrus stories show LINEAGE
papyrus stories versions list LINEAGE
```

`list` reads the table indexes, newest change first, and needs no search document: with no flag every current Story, `--stage` for one stage, or `--type` with `--status` for one kind in one status (newest published first), and `--since`; a flag no index serves is refused and points to `search`. `search` reads the site's search document and ranks best first: star ratings and freshness count together (a Story loses half its freshness every 7 days) and Stories rated 1 or 2 stars come after unrated ones. `--sort` is `quality` (default), `recent` or `stars`. Spiked and retired Stories are left out unless `--include-archived` (or `--stage` names one); held Stories are listed. Only originals in the site's main language are listed unless `--language es-419` (or `all`) is given. Filters: `--stage`, `--status`, `--type TYPE` (one of the site's own Story types), `--section`, `--min-stars`, `--since`. Each line is stars, stage, status, date, title, lineage id and, for a search, where it matched; the last line is `total N` and `more: add --next-token T`. The lineage id is what every other `stories` command takes. The old `--sort rank`, `--bucket`, `--stars` and `--max-stars` are gone. `show` prints the headline, a `signals` line, each stage move, its References by lineage id and its agent notes; `--json` prints the Story and its related Stories only.

### Concepts
**Lane:** both. Read only.

```sh
papyrus knowledge concepts search --list
papyrus knowledge concepts search "license plate" --limit 10
papyrus knowledge related list "License plate readers" --limit 10
papyrus knowledge proposals list --kind concept --status accepted --limit 20
```

- `search --list` prints every accepted concept. Free text matches names and aliases first, then (where the site has a concept index) by meaning; duplicates are flagged and the answer says when only names were matched.
- `related` lists the concepts near one: confirmed links, aliases, and concepts that appear together on published Stories and accepted References. It finds the concept the way `references concepts link` does (exact name, alias, `#hashtag` or node key).
- `knowledge proposals list` lists the concepts waiting for a decision (`--status proposed`, the default); the concepts you can tag with are `--status accepted`. It lists, it does not search: use `search`.

### Review proposals
**Lane:** both. **Writes:** approve and reject write; every write quotes the `revision` that `proposals show` printed.

```sh
papyrus knowledge proposals list --kind concept
papyrus knowledge proposals show concept:person--ada-lovelace
papyrus knowledge proposals approve concept:person--ada-lovelace --revision 2026-12-07T10:00:00Z
papyrus knowledge proposals reject concept:person--ada-lovelace --revision 2026-12-07T10:00:00Z --reason "Not a person the site covers"
```

A proposal is `concept:<node key>`, `relation:<relation id>` or `cluster:<proposal id>`. `show` prints the evidence: how many mentions are confirmed, and which Stories and References mention the concept. Approving a concept confirms the mentions found for it. A stale `--revision` is refused: read it again. An agent's decision is recorded as `ai`. `knowledge concepts merge DUPLICATE --into KEY --revision R` merges a duplicate and needs operator credentials (`papyrus --auth iam`).

### Check what we already cover (before you pitch)
**Lane:** both. Read only. Run it **before** you create a Story, assign research or pitch a lead, and do not skip it because you searched the web first.

```sh
papyrus stories coverage "Stuff's system treated an updated police release as a fresh story"   # the lead in your own words
papyrus stories coverage --reference REFERENCE_ID                                                # a Reference already in the corpus
papyrus stories coverage --url https://example.org/the-report                                    # a page already in the corpus
papyrus stories coverage --story LINEAGE --limit 15 --json                                      # a Story, by its text and the References it cites
```

Give exactly one lead. It answers with a short ranked list of published Stories and active drafts of any Section and any age: each with its console link, what it already covers (its dek) and the evidence for it (words it shares, References both rest on, the topic cluster the lead falls in). **If a search is broken the command fails with that error**, and you may not record "no prior coverage" from it (for example a free-text lead could not be embedded because no OpenAI key is available here: give `--reference`, `--url` or `--story` instead). A site with no stored topic analysis has no cluster source; that is not an error (`papyrus topics context` stores one). Then read the Stories it lists (`papyrus stories show LINEAGE`) before you decide what overlaps; the list is a pointer. Record the outcome on the Story's `coverage` step with a findings note: what your new evidence adds, and one recommendation (update an existing Story, a follow-up, or a new story). This is not the recent-Reference trend scan: that finds emerging leads, this checks one lead against the whole archive.

### Suggested links for a Story
**Lane:** both. Read only.

```sh
papyrus stories links suggest LINEAGE --kinds articles,posts,references --limit 10
papyrus stories links suggest LINEAGE --include-linked --json
```

Ranks published articles and posts and accepted References that share the Story's concepts (rare concepts count most), shows the shared concepts and the path, and prints the exact command that would link each one. Already linked items are left out unless `--include-linked`. It writes nothing: run the printed `stories related link` or `stories references link` command yourself, and for a Story target also work an inline hyperlink to its public address into the body copy (a link is both).

### Suggested links for a Reference (operator only)
**Lane:** operator.

```sh
papyrus references suggest-links --corpus-id knowledge-corpus-ai-ml-research --reference-id REFERENCE_ID --dry-run  # (command line only)
```

Needs the vector index. Signed in it fails with `Missing PAPYRUS_S3_VECTOR_INDEX_ARN`: do not retry it as an editor; tag by hand with `references concepts link` after `knowledge concepts search`.
