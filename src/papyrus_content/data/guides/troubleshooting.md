# Troubleshooting

The exact text of an error you may meet, its cause and the fix.

| Exact text | Cause | Fix |
| --- | --- | --- |
| `User-session intake accepts source_uri, item_id, title, media_type and ingestion_rationale only.` | The catalog still has the `id` field `make-catalog` writes, or another extra field | Delete `id` (and anything else) from every item |
| `Every source needs a title and ingestion rationale.` | `make-catalog` leaves `title` null and writes no rationale | Fill `title` and `ingestion_rationale` |
| `Unknown --corpus-key: ai-ml-research` | `references prepare-catalog` reads a local steering file | Do not use `prepare-catalog` signed in; go straight to `create-from-catalog` |
| `Requested publication X does not match the hosted canonical corpus ai-ml-research; publication binding mismatch.` | Wrong `--corpus-key` | Use the site's publication key, or omit the flag |
| `User-session catalog intake supports --status pending only` | `--status accepted` signed in | File pending, then review |
| `timed out` / `The read operation timed out` / `GraphQL request failed: The read operation timed out` | 30 second default timeout; outcome unknown | `export PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300`, then run the identical command again |
| `N of M sources were not confirmed` | Some creates timed out | Run the same command again; recorded sources are returned unchanged |
| `Missing PAPYRUS_S3_VECTOR_INDEX_ARN and custom.knowledgeQuery.s3VectorIndexArn` (then a Python traceback) | `references suggest-links` needs the vector index; an editor cannot reach it | Do not retry; use `stories links suggest` and `knowledge related list`, then tag with `link-concept` (PPY-b3032b) |
| `'x' means more than one concept; name one by its node key: a, b` | `link-concept` with a name two concepts share | Pass the node key it lists |
| `No vector index is configured ... so only names were matched.` | The site has no concept index, so `knowledge concepts search` matched names and aliases only | Search by name, list with `--list`, or use `knowledge related list NAME` |
| `site_update_live: refused [not_found]: No published Story with lineage id ...` | The Story has no published version | `stories publish` first |
| `Unknown argument(s) for papyrus_link_stories: see_also_references.` | The field was retired: a Reference is not linked with `papyrus_link_stories` | `papyrus stories references link LINEAGE --reference REFERENCE_ID [--role LABEL]`. A Story target is a link only with both the relation and an inline hyperlink in the copy |
| A Reference you linked is not on the Story's Related findings rail | It is not accepted yet, or the Story's own citations list already has its address, or the page has not been refreshed (about five minutes after the link) | Accept it (`references approve`), check `stories show LINEAGE` lists it |
| `No concept is named 'x'. Name an existing concept by its name, alias, #hashtag or node key.` | `references concepts link` or `stories concepts link` with a name no accepted concept has | `link-concept` never creates a concept: check `knowledge proposals list --status accepted`, or make the first one with `references create-concept` |
| `--predicate must be one of related_to, cites, supports, contradicts.` | Invented a predicate | Use the closed list |
| `references create-from-catalog no longer accepts --apply` (`... no longer accepts --apply. Writes now run by default; use --dry-run to preview.`) | Old habit | Remove `--apply` |
| `content publish failed [not-found]: No item LINEAGE` | `--id` takes the version id | Use `LINEAGE-vN` |
| `content publish failed [placeholder-slug]: ... still has the placeholder slug` | Story has a draft slug | `papyrus stories update LINEAGE --version-id <version-id> --revision <revision> --slug ADDRESS` |
| Publish refuses an untyped Story | `type` is `untyped` | `papyrus stories update LINEAGE --version-id <version-id> --revision <revision> --type article` (or `post`); `stories create --type` sets it at creation |
| `This newsroom is on hold for a move [since TIME]. Reading works; saving is refused until the hold is lifted.` | An operator put the newsroom on write hold (`papyrus system newsroom hold on` (command line only)) so nothing changes before it moves; every write to its tables and buckets is refused, on every lane and tool | Do not retry, route around it or lift it yourself: reads and the public pages still work. Tell the person moving the site; `papyrus system newsroom hold status --outputs stack:<backend root stack> --profile <profile> --expect-account <account>` (command line only) says whether it is held, and `hold off` lifts it |
| `Not signed in to SITE; run papyrus login SITE` | Site not signed in | `papyrus login SITE` |
| `No session; run papyrus login SITE` | Expired or missing session | Sign in again |
| `papyrus-root-guard blocked cross-root invocation detected` | Running inside a Papyrus checkout with another install | Run from another folder, or `--allow-cross-root` on purpose |
| `Unsupported papyrus command: GROUP CMD` | Misspelled or unbuilt command | `papyrus GROUP --help` lists the commands |
| `N paths is over the cap of 25 paths per call` | Purge too wide | Narrow it; never force more than you need |
| `Sign-in needs local port 3001 ... already in use` | Another program on the login port | Stop it, log in again |
| `Missing amplify_outputs.json` / endpoint errors on the operator lane | Not signed in and no outputs file | Sign in, or run from a site checkout with the outputs file |
| `Not signed in: run papyrus login <site>` | No session and no lane named (the signed-in lane is the default) | `papyrus login SITE`; a job that runs as its own AWS role adds `papyrus --auth iam` (or `PAPYRUS_GRAPHQL_AUTH=iam`) |
