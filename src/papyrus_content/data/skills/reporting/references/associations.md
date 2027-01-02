# Associations: Concepts and related content

Part of the reporting skill (`papyrus skills show reporting`).

Three different things; never mix them up.

| Association | Command | Relation | Meaning |
| --- | --- | --- | --- |
| Concept tag | `stories concepts link` | `tagged_with` | the Story is about this accepted Concept |
| See also | `stories related link` | `see_also` | "read this too": another published Story or Post (`--to`) |
| Reference link | `stories references link` | `uses_evidence`, with an optional role | a Reference that belongs with the Story: one the Story is `based_on`, one you `cited` or `consulted`, or one it simply goes with. The same command for every reason; `--role` is an optional label (`consulted`, `cited`, `based_on`, `see_also` or any short label) |

The only relation names are `see_also`, `tagged_with` and `uses_evidence` (plus `mentions`, which the system writes). Never pass or invent a relation name; no command takes one. Rows named `related_to` are legacy being migrated: never write one, and report any that `papyrus stories list-link-problems` (command line only) shows. No purging: a link command changes the record, and the page refreshes by itself within about five minutes. Do not run any purge or invalidation.

### 1. Find the Concepts

A Concept is an accepted node in the site's knowledge graph. You can only tag with one that exists: matching is exact (name, alias, #hashtag or node key, case ignored); nothing is created, guessed or fuzzily matched.

```bash
papyrus knowledge concepts search "what the story is about, in a sentence" --limit 10
papyrus knowledge concepts search --list            # every accepted Concept, alphabetical; works without any key
papyrus knowledge related list --concept "Waymo" --limit 10
```

- Search by meaning needs a vector index and an embedding key. Without them the command prints a NOTE and matches names only. When you see that note, do not conclude "no Concept exists": run it with several short phrases (the product, the method, the field, the people or organizations, the problem), then read `--list` and choose from the names yourself.
- Search with the Story's main subjects, not pasted paragraphs. Try the title, then each named organization, method and domain term from the body.
- `concepts related` shows Concepts near one you already trust (confirmed links with the editor's explanation, aliases, co-occurrence): use it to find the sibling Concepts you did not think of.
- `stories show` does not list Concepts. The Concepts a Story already carries are the `direct` ones on the `concepts:` line of `stories links suggest`; `link-concept` also reports `exists` for a tag already there.
- A Reference can be tagged the same way: `papyrus references concepts link --reference REFERENCE_ID --concept "Name" --note "why"`.

Tag the Concepts the Story is substantively about (usually 3 to 8): its central subject, the methods and organizations it analyses, not every term it mentions. Prefer a specific Concept over a broad parent, and add the broad one only if readers would browse by it.

```bash
papyrus stories concepts link LINEAGE --concept "Name" --note "why it fits"
papyrus stories concepts link LINEAGE --concept "#hashtag" --note "why it fits"
```

Read each result line: `exists` means it was already tagged (nothing written); `rejected` means a person rejected that tag, so leave it; a Concept with no published page is given one when you tag it (`pagePublished`); a warning that its tag "will not show on the live Story page" means an editor set it to have no page, so say so in your findings note: the concepts step is done only when at least one tag shows. An unknown name lists the closest accepted Concepts: choose one of those or drop the tag. If the right Concept does not exist, make it with `papyrus knowledge concepts create --name NAME --description TEXT` (it runs on your editor sign-in), then tag the Story with it; do not substitute a vaguer one.

### 2. Find related Stories, Posts and References

```bash
papyrus stories links suggest LINEAGE --limit 8
papyrus stories links suggest LINEAGE --kinds references --limit 10
papyrus references search "short topic phrase" --limit 10     # find a specific Reference by keyword and meaning
```

`suggest-links` is read only and needs no key. It starts from the Story's tagged Concepts (so do step 1 first; a Story with no Concepts returns nothing), widens to nearby Concepts, and ranks published articles, posts and accepted References that carry them. Each line shows the shared Concepts, the path (`direct`, or `via A, then B`: weaker) and the exact command to link it. It leaves out the Story itself and what is already linked. The score only orders the list: you judge each candidate. `references search` is the way to look for one particular source the ranking missed; its `--json` gives each Reference's `id` and `lineageId`.

Judge each candidate by reading its title and, for anything you will link, its summary (`papyrus stories show CANDIDATE` for a Story; `papyrus references show REFERENCE_ID` for a Reference). Link when a reader finishing this Story would want that one next: it extends, contradicts, supplies the method or data behind, or is the same case from another angle. Do not link when:

- the only overlap is a broad shared Concept or a `via` path through an unrelated Concept;
- it is the same document or the same finding the Story already cites (cite or consult it instead);
- it is thin, off-topic, a restated headline, or says the opposite without the Story addressing it;
- a better candidate covers the same ground (link the best one or two per angle, not all).

```bash
papyrus stories related link LINEAGE --to OTHER_LINEAGE_OR_SLUG --note "why"
```

**Linking a Story to another Story is always both steps.** First work a natural inline hyperlink into the body copy, built from the other Story's public address (`story_public_path`; the id address on id-address sites, never a slug) and saved as a new draft version; then store the relation with the command above. The relation alone leaves the reader with nothing in the text, and the hyperlink alone leaves no stored association. This applies to a Reference target only as the relation (`--reference`); a Reference you relied on is evidence.

`papyrus stories related link` checks every target before writing anything; a target should be published (an unpublished one gets a warning and will not show). Repeating a link writes nothing. A Reference is never linked here: use `papyrus stories references link LINEAGE --reference REFERENCE_ID [--role LABEL]`, whatever the Reference's role. Every linked, accepted Reference shows on the Story's Related findings rail except one already in its citations list, so link a Reference once and give the role only when it says something. `papyrus stories related unlink` takes a see-also link back.

Audit what you did: `papyrus stories list-link-problems --story LINEAGE` (command line only) (read only) lists links and tags that are not the official shape.

### 3. The checklist steps

Every Story's checklist has steps for these two associations (`papyrus stories procedure show LINEAGE` lists the exact keys on your build: `concepts`, "Associate with relevant Concepts", and `related_content`, "Add related associations"). Where required they block publishing like the review steps. `concepts` is closed with a findings note, or skipped with a reason. **`related_content` is measured: it closes by itself when the Story has at least one linked Story and at least one linked Reference** (a kind that `papyrus stories links suggest` has no candidate for is met by itself). It cannot be marked done by hand. Associations are part of drafting, not an afterthought: once the draft exists, the suggestions are already stored on the Story and the well-matching References are already linked (role `see_also`; unlink one that does not belong), so read `papyrus stories procedure show LINEAGE`, which names what is missing and the exact command, and finish it before you ask for rating or publishing. "At least one" is the floor, not a target: link every Story and Reference that earns its place.

```bash
papyrus stories steps complete LINEAGE --step concepts --state done --note "Tagged: A, B, C. Considered and left out: D (too broad). Wanted but missing: E."
papyrus stories steps complete LINEAGE --step related_content --state skipped --reason "No published Story or accepted Reference shares more than a broad Concept."
```

For every Story relation you stored, the hyperlink must be in the copy of the current version too: the step counts relations, so the copy is your part of the work. A skip of `related_content` is the exception for a Story where nothing fits; it needs a specific reason, which stays on the record and is shown in the status and in the answer when the Story publishes. Mark `concepts` `done` when you did the work, even if the answer was "tag nothing", and the note says what you added and what you left out and why; `not_applicable` when the step cannot apply to this Story. A `step --dry-run` previews it.

### 4. Create a Story, a note

`papyrus stories create --title TEXT --type post|article [--section KEY] [--stage idea|reporting] [--reference REFERENCE_ID] --dry-run` makes a Story at a stage (default `idea`); `--type` names the Story type, and a Story with no type cannot be published (`papyrus stories update LINEAGE --version-id <version-id> --revision <revision> --type post` fixes an unpublished one). A post has no byline: never put "By ..." in a post body. Write your reasoning on the record with `stories agent-note` (not `stories note`).
