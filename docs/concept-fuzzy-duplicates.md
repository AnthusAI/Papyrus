# Near-duplicate check of a Concept create

Creating a Concept (`papyrus knowledge concepts create --kind K --name N`, the signed-in editor lane, the hosted `papyrus_write` tool, and the operator command) refuses a name that looks like a Concept of the same kind, and names that Concept so the caller adds the name to it as an alias instead. Editors and agents get the same check; there is no person-only gate.

The rules are `src/papyrus_content/knowledge_snapshot/entity_duplicates.py` with `data/entity-duplicate-rules.yml`:

| Rule | Fires when | Example |
|---|---|---|
| `same_name`, `leading_word` | equal once case, punctuation and a leading `The`/`A`/`An`/`And` are ignored | `The NTSB`, `NTSB` |
| `acronym` | a single upper case token is the initials of the other name | `NTSB`, `National Transportation Safety Board` |
| `surname` (people) | a single word is the last word of exactly one full-name person | `Musk`, `Elon Musk` |
| `containment` (organizations) | one name is a whole-word start or end of the other | `Redwood`, `Redwood Research` |

## Going past a warning: `--distinct-from`

A fuzzy warning (`acronym`, `surname`, `containment`) is a judgement, so the caller can overrule it: two people who share a surname, or `Open Source Initiative` beside `Open Source`. The refusal says how: add the name to the flagged Concept as an alias (`knowledge concepts edit-aliases --key KEY --add NAME`), or, if it is a different thing, run the create again with `--distinct-from KEY` (repeatable on the CLI; on the connector `distinctFrom` is a string of node keys separated by semicolons, or a list). Same flag, same behaviour, on the signed-in CLI, the hosted tools and the operator command.

* The create goes ahead and records the answer: a `ConceptMatchKey` row `<kind>#distinct#<folded name>` under each Concept named. A later create of the same name does not meet that warning again, and the consumer's re-filing of the flagged Concept leaves the row alone.
* It silences only the fuzzy rules. A same-name, leading-article (`The NTSB`) or alias clash is the same name, not a judgement, and stays refused; `--distinct-from` does not change that.
* A key that names no Concept is refused (`No entity ...`), so a typo cannot silently skip the check.

## How each rule is answered from an index

No create compares a name with every Concept of the kind (PR #2817 removed those reads from the signed-in create; this restores the rules).

* `same_name`, `leading_word`, alias clashes and cross-kind ambiguity: the `EntityLabel` name index (`concept_candidates.clash_candidates`), unchanged.
* `acronym`, `surname`, `containment`: the `ConceptMatchKey` model. Each check of `entity_duplicates.py` already declares `file_under(name)` (the keys a name is filed under) and `look_under(name)` (the keys the names it could match are filed under). A row is one filing: `matchKey = <kind>#<check>#<side>#<value>` (for example `organization#acronym#long#ntsb`, `person#surname#full#musk`), with the tenant in front on a shared stack, like `nameKey`; `entityId` is the Concept's lineage id. A create queries the keys its own name looks under (`concept_match_keys.lookup_keys`), reads the few Concepts found by lineage, and asks the same `DuplicateFinder` the operator lane has always asked (`concept_match_keys.fuzzy_candidates`, `candidates_for_create`). The surname rule fires only when exactly one full name has the surname, so a full-name candidate also reads the `full` key of its own surname. The tests prove the indexed answer equals the answer over the whole kind.

The cost of a create follows the few names that share a key, not the size of the catalogue. Both lanes call `candidates_for_create`, so they agree by construction; `knowledge_entities_add` no longer lists the Concept table (`whole_table_reads.json` for `knowledge_snapshot/commands.py` goes 15 to 14).

## Who writes the rows

The `SemanticNode` stream consumer (`amplify/functions/entity-label-sync`, `entity_labels/stream.py`) writes them, next to the name rows. On every change of the names, kind, status or version state of a current Concept it brings that Concept's rows to `concept_match_keys.keys_of` (only an accepted, current Concept has any); a removal of the current version deletes them. A row that outlives a rejection or a replacement is harmless: the Concepts a create finds are read afresh and filtered by `is_target`.

Indexes (`amplify/data/schema.ts` and `resource.ts`, model `ConceptMatchKey`, in the `semantic` optional group): `matchKey` (`listConceptMatchKeysByMatchKey`, the create's read) and `entityId` (`listConceptMatchKeysByEntityId`, the consumer's read of a Concept's own rows). Neither lists a tenant; `matchKey` is class `open` in `scripts/lib/tenant-key-classes.ts`.

## Rollout

1. Deploy (the new table and the consumer's extra permissions). New and changed Concepts are filed from then on.
2. Backfill the Concepts that exist: `papyrus --auth iam knowledge concepts backfill-labels` (dry run, reports `matchKeysCreated`), then `--apply`. It is the existing resumable name-row pass (`entity_labels/backfill.py`) and files the match keys in the same sweep; a Concept already in order writes nothing, so an interrupted pass is simply run again. Until it has run, the fuzzy rules miss the Concepts not yet filed (the state before this change) and the exact checks still apply.
3. Verify: `papyrus knowledge concepts create --kind organization --name NTSB --dry-run` against a site that has `National Transportation Safety Board` is refused with `looks like`.
