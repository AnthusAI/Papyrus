# Curate References

Add a source, find a Reference, read what was captured, read its current version-id and revision, then accept, reject, rate, file or tag it.

Add a source by its address. It is approved at once and never waits in the queue; the answer says it was added by hand. `--stars` (1 to 5) and `--section` are optional and are applied in the same command. The command returns as soon as the Reference is recorded; its text capture, preview and prediction continue on the site, and `references show` prints their progress:

```
papyrus references create https://example.org/report --title "City budget report" --rationale "Primary source for the budget story" --stars 4 --section security
```

Search for candidates and open one:

```
papyrus references search "climate bill" --limit 10
papyrus references show ref-123
papyrus references text show ref-123 --length 5000
```

`read-text` prints a slice of the captured text with its total length and the offset to read next (`--offset`). `show` prints the `--version-id` and `--revision` to quote. Run the decision with papyrus_write:

```
papyrus references approve ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Primary source"
papyrus references reject ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Off topic" --reason-code out_of_scope
papyrus references set-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --stars 4
papyrus references clear-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z
```

A decision an agent makes on the hosted tools is the agent's own, and the Cyclotron learns nothing from it. When a person asked for it, say who and give their words, and it counts as that person's, so its reason teaches the Cyclotron. Both flags are optional; quote what the person really said, and leave them off a decision nobody asked for:

```
papyrus references reject ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Off topic" --reason-code out_of_scope --on-instruction-of "Ada Editor" --quote "Reject the obvious ones and say why"
```

A rejection needs a `--note`. A rating approves the Reference: a star on a pending, rejected or archived Reference accepts it as the person who rated, a star on an acceptance the router or an agent made confirms it as theirs and keeps its section, and a person's own acceptance is left as it was; `clear-rating` never changes the status. A person's rejection wins over an agent's star: a star from an agent on the hosted tools is saved but leaves a Reference a person rejected rejected. `papyrus guide ratings` has every rating rule, Stories included. After a decision the Reference has a new version, so run `show` again before the next write.

File an accepted Reference in a section, and tag it with a Concept that already exists:

```
papyrus references set-section ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --section security
papyrus references concepts link ref-123 --concept "city council"
papyrus references concepts unlink ref-123 --concept "city council" --note "Not about the council"
```

`link-concept` never creates a Concept: find one with `papyrus knowledge concepts search`, or make one with `papyrus knowledge concepts create --name NAME`. `unlink-concept` rejects the tag, so it records who removed it and why.

## File pending References from a list of URLs

The verified editor path for filing pending References. **Lane:** editor (works for the operator too). **Writes:** yes; `--dry-run` previews.

```sh
printf 'https://example.org/story-one\nhttps://example.org/story-two\n' > sources.txt
papyrus references make-catalog --input sources.txt --output catalog.json  # (command line only)
```

`make-catalog` prints `references make-catalog COUNT catalog.json` and writes `{"schema_version": 1, "items": [...]}` with `source_uri`, `title` (null), `item_id` and **`id`**. The signed-in intake accepts **only** `source_uri`, `item_id`, `title`, `media_type` and `ingestion_rationale`, so edit the file: delete `id`, fill `title`, add `"media_type": "text/html"` and a one or two sentence `ingestion_rationale` saying why you are filing it. A finished item:

```json
{"schema_version": 1, "items": [{"source_uri": "https://example.org/story-one", "item_id": "url-ref-f989da592b8e65b5", "title": "A real title", "media_type": "text/html", "ingestion_rationale": "Primary filing for the plate-reader case."}]}
```

```sh
papyrus references create-from-catalog --catalog catalog.json --corpus-key ai-ml-research --status pending --dry-run  # (command line only)
papyrus references create-from-catalog --catalog catalog.json --corpus-key ai-ml-research --status pending  # (command line only)
papyrus references list --status pending --limit 10
```

- The dry run prints `references create-from-catalog intake user-session items=N status=pending` and `apply no (preview only; server authorization and deduplication not executed)`.
- The real run prints one line per source, then `summary created=N already-existed=M not-confirmed=K`. A source this run created prints `created N/M URL REFERENCE_ID pending`. A URL already recorded in the corpus prints `already-existed N/M URL REFERENCE_ID status=<current status> (existing; requested pending not applied)`: the Reference keeps whatever status it has (an accepted one stays accepted), and `--status` is never applied to it. Check the line before you treat a source as newly filed. A backend older than the CLI cannot say which it was, and the line is `outcome-unknown` instead. It sends one source per request because one source takes 6 to 12 seconds.
- `--corpus-key` is the **site's publication key** (`ai-ml-research` on Machines on Machines). It is not the corpus record id and not the site name. On 5.100.0 `knowledge-corpus-ai-ml-research` is also accepted, the flag may be omitted (the site's one canonical corpus is used), and a wrong key fails with `Requested publication bogus does not match the hosted canonical corpus ai-ml-research; publication binding mismatch.`
- `--status` must be `pending`; accept or reject with the review commands afterwards.
- If a source reports `timed out`, run the identical command again.
- Each Reference id looks like `reference-knowledge-corpus-ai-ml-research-url-<64 hex>-v1`. Within about five minutes the router captures the text and writes the summary and the prediction.
- `--ingestion-rationale TEXT` supplies one rationale for every item that has none (an item's own `ingestion_rationale` wins). Every item still needs a `title`: `Every source needs a title and ingestion rationale.` is the error when either is missing.
- Capture can fail quietly: a site that refuses the request (`blocked`, `http_4xx`) leaves no text and no summary, and a script-heavy page can be cut. Check with `papyrus references text show ID` before you rely on a Reference.
- **SEC filings (sec.gov):** EDGAR refuses anonymous automated requests (`Your Request Originates from an Undeclared Automated Tool`). Its rule is a declared `User-Agent` that names the requester and a contact. Never invent an address and never put a real one in a file you commit. Ask the person for a contact, or use the one configured for the site. Prefer the SEC's structured endpoints for deal terms and financials: `https://data.sec.gov/submissions/CIK##########.json` (the filing list) and `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` (reported values), sent with that declared `User-Agent`, over reading a 300,000-character 10-K page. A filing page captured by the router is cut at about 400 KB of HTML, before the notes to the financial statements.
- Do **not** use `references prepare-catalog` signed in: it needs a local steering config and prints `Unknown --corpus-key: ai-ml-research`.

## Tag a Reference or a Story with existing concepts
**Lane:** both. **Writes:** yes; `--dry-run` previews.

```sh
papyrus references concepts link REFERENCE_ID --concept "License plate readers"
papyrus references concepts unlink REFERENCE_ID --concept "License plate readers" --note "Not about it"
papyrus stories concepts link LINEAGE --concept "License plate readers"
```

Edge: `tagged_with`. A concept is found by exact name, alias, `#hashtag` or node key; it **never creates one** (make it with `papyrus knowledge concepts create`). An unknown name lists the closest accepted concepts; a concept already tagged prints `exists` and writes nothing. A name that two concepts share (`prompt injection` is both `topic--prompt-injection` and `editor_concept--prompt-injection`) is refused: pass the node key. A concept with no public wiki page prints a `warning` line (the tag is kept; the page just shows no link until a page exists). Output row: `references concepts link REFERENCE NODEKEY NAME [no public page] dry run|write|exists`.

## Create a concept while linking the first Reference
**Lane:** editor. **Writes:** yes; `--dry-run` previews.

```sh
papyrus references create-concept REFERENCE_ID --concept "License plate readers" --display-name "License plate readers" --dry-run  # (command line only)
```

An editor, or an agent working for one, can also make a Concept on its own with `papyrus knowledge concepts create --name NAME [--aliases "A; B"] [--description TEXT]` (the same on the hosted tools, no AWS login). If the name looks like a Concept the site already has (an acronym and the name it abbreviates, a surname and the one full name that has it, an organization name that starts or ends another's, a leading "The"), the command refuses and names that Concept: add the name to it with `knowledge concepts edit-aliases --key KEY --add NAME` rather than making a second one (`docs/concept-fuzzy-duplicates.md`). If it really is a different thing (two people who share a surname; `Open Source Initiative` beside `Open Source`), repeat the command with `--distinct-from KEY` for each flagged Concept: it is made and the answer recorded. A same-name or alias clash is the same name and stays refused. This command is for a Reference's own Concept. For later References use `link-concept`, which never creates one and stops an unknown name with `No concept is named 'x'`.

## Link a Reference to another Reference
**Lane:** editor.

```sh
papyrus references related link REFERENCE_A --to REFERENCE_B --predicate supports --note "Same case, second source"
```

Predicates: `related_to`, `cites`, `supports`, `contradicts`. There is no command to update or remove a link; running it again with the same predicate changes nothing (see "Not built yet").

## Link two concepts
**Lane:** editor.

```sh
papyrus knowledge concepts link --key CONCEPT_KEY --to OTHER_CONCEPT_KEY --note "Why they relate" --dry-run  # (command line only)
```

## Make a Concept with its aliases (editors), and merge a duplicate (operators)
**Lane:** `create` is editorial (your sign-in, no AWS; it makes an `editor_concept`; other kinds come from the extractor and `proposals approve`/`concepts adopt`). `list-duplicates` and `merge` are operator (`--auth iam`). **Writes:** yes; `--dry-run` previews the command-line ones.

```sh
papyrus knowledge concepts create --name "Post-quantum cryptography" --aliases "PQC; quantum-safe cryptography" --description "Encryption designed to resist quantum computers."  # an editor, on the sign-in; the hosted tools too
papyrus knowledge concepts list-duplicates --kind person  # (command line only)
papyrus knowledge concepts merge person--musk --into person--elon-musk --revision 2026-12-07T10:00:00Z --dry-run
```

`add` creates the accepted entity or finds it, adds every `--alias`, and refuses a name that duplicates an accepted entity of the kind (it names the entity to use). When a name is also the name of an entity of another kind, or of a concept, the command tags the entity and the ones it shares the name with with the **Disambiguation** concept, in code, so do not tag by hand. `duplicates` only reads: it lists the pairs the duplicate rules catch and the `merge` command for each. `merge` supersedes the duplicate (`--from`), keeps its name and aliases on the entity that stays (`--into`) and moves its item mentions and relations; afterwards run `knowledge concepts write-registry`, `knowledge snapshot`, then `knowledge wiki sync` (the duplicate's page is left as it is: the sync never takes a page down). The knowledge run also asks the duplicate rules before it makes or accepts an entity: a candidate that is only another spelling is linked to the entity it duplicates and its name becomes an alias; one that only looks like a duplicate is held back with a proposal for a person.

## Link a Story to its References and to other Stories
**Lane:** both. **Writes:** yes; `--dry-run` previews.

```sh
papyrus stories references link LINEAGE --reference REFERENCE_ID --role cited --citation-key lemley2026
papyrus stories references link LINEAGE --reference REFERENCE_ID --role consulted --note "Read, not used"
papyrus stories related link LINEAGE --to OTHER_LINEAGE --note "Earlier coverage"   # also work an inline hyperlink to the public address of OTHER_LINEAGE into the copy (a Story link is both)
papyrus stories references link LINEAGE --reference REFERENCE_ID --note "Goes with this Story"   # no role is fine
papyrus stories references unlink LINEAGE --reference REFERENCE_ID
```

This is the one link between a Story and a Reference, the same command on the command line and in the connector. `--role` is an optional label: `consulted`, `cited`, `based_on`, `see_also` or any short label (no role is fine; linking again changes it, and `based_on` is never weakened). Every linked, accepted Reference shows on the Story page's Related findings rail, ranked by stars and recency, except one the Story's own citations list already has; the page is re-rendered by the command, so it shows after a refresh within about five minutes. There is no separate see-also link for a Reference. `--citation-key KEY` stores the key on the link: `stories show` lists it beside the Reference, and the story-writing drafts cite the Reference by it. Give it when you link a Reference the body cites, using the key the body's citation uses; without it the link carries no key (`stories show` leaves the column empty) and the drafts make one from the Reference's lineage id. `stories create --reference ID` links `based_on` at creation. `stories related link --reference` (see also) needs an **accepted** Reference: a pending one is refused and nothing is written. A link in either direction counts as the same link.

## Rate a Reference or a Story

Rating rules, for References and for Stories, are in `papyrus guide ratings`: a rating approves a Reference, an agent suggests and a person decides a Story's stars, and a person's decision wins.
