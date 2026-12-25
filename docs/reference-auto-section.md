# Automatic Section of accepted References

A site's public pages group References by newsroom Section (on Machines on Machines, the Videos and Findings pages), and a Reference with no
Section cannot be grouped. Tagging used to be optional and by hand. Now an accepted Reference is given a Section automatically when the site
cyclotron is sure enough, and never against a person's choice.

Code: `src/papyrus_content/site_auto_section.py` (the rules, the phase and the command), `src/papyrus_content/reference_neighbours.py` (the neighbour evidence and the
numbers a vote records), the site function's automatic lane in
`setReferenceSection` (`amplify/functions/category-action/handler.ts`), the calibration pairs in `src/papyrus_content/section_proof.py`.
Specs: `features_backend/references/reference-auto-section.feature`, `features_backend/references/section-neighbours.feature`,
`features_backend/references/vote-neighbour-numbers.feature`, `src/papyrus_content/site_auto_section_test.py`, `src/papyrus_content/reference_neighbours_test.py`,
`scripts/test-reference-section.ts`, `scripts/test-vote-neighbours.ts`.

## What decides the Section

The **site cyclotron's section selector** ([Cyclotron, "Site cyclotron: a classifier per Section"](cyclotron-priming.md#site-cyclotron-a-classifier-per-section)).
Nothing new was needed: it is the same Jev decision model, store and review program as every site cyclotron classifier, its labels are the site's
enabled Section ids (prefixed ids such as `machines-on-machines#security` work as they are), its rubric is seeded from each `NewsroomSection`
record's title, mission and policy (never from code), and it learns only from Sections editors chose. A machine Section never teaches it
(`human_section_for_review` refuses `curationSectionActorKind: cyclotron`).

**Labelled data** is every accepted Reference a person placed in a Section: an accept that named one, or `papyrus references set-section`
(the console and the CLI agents acting in a person's session record `human`). Stories editors filed in Sections are a second source that is not
used yet (see "Not yet built").

## When a Section is "sure enough": learned, per site, from held-out editor choices

There is no fixed confidence. The threshold is learned from the **approved Section proof** (`papyrus references prove-site-sections --apply`,
report `cyclotron-section-proof/v1`), which cross-validates the selector: every Reference an editor placed is decided once by a fresh cyclotron
taught only by the other folds. The proof now records one `(confidence, agreed with the editor)` pair per held-out Reference in
`selector.calibration` (numbers only, no Reference). From those pairs the threshold is the smallest confidence at which the held-out decisions at
or above it agree with editors with a **Wilson 95% lower bound at or above the target precision** (`autoSection.precision`, default 0.9): the rule
the automatic accept uses for relevance (`auto_accept.learn_threshold`).

- With too few held-out choices, or choices that disagree too often, no confidence qualifies: **nothing is set**, and the reason is printed
  (for example "no confidence reaches the target precision 90%: 60 held-out editor Section choices, best 95% lower bound 84.0%").
- A proof run with another decision model than the cyclotron's, a dry-run proof, or no proof gives no threshold either.
- So does a proof of another Section list: the selector's id names its Section set, and the proof's selector must be the site's
  current one. (`decide-site-sections` and `prove-site-sections` read the Section seed file on a single-tenant backend, `auto-section` reads the
  `NewsroomSection` records; if the two differ, this check says so instead of applying evidence about other Sections.)
- The proof teaches each fold with four fifths of the labels and the live cyclotron with all of them, so the measured agreement is, if anything,
  pessimistic.

## The rules

| | |
| --- | --- |
| Which References | Current, accepted, and with a Section nobody but the machine has touched (`person_owns_section`). |
| A person set a Section | Never changed. A Section recorded with an accept before the actor kind existed counts as a person's. |
| A person cleared a Section | Never re-tagged: the clear records who and `curationSectionActorKind` (`human`, or `agent` for an operator on AWS credentials). |
| Below the threshold, or the neighbours disagree | No Section. A Section the machine set earlier whose newest decision no longer reaches the threshold, or that the neighbours no longer support, is cleared by the machine. |
| A new version | The selector's decision is about one version (`subjectVersionNumber`); a new version is decided again and the machine's own tag follows it. |
| The Section list changes | The selector's id names its Section set, so a changed list is decided again by the new selector. |
| Race with a person | The site function checks ownership again at the write and refuses quietly (`skipped`), so a person who acted first wins. |

## Neighbour evidence: what editors did with the closest References (PPY-f41e27)

The selector's confidence alone is not the only thing known about a Reference. The site's vector index also says which accepted References are closest to it, and
editors have already filed many of those in Sections. So the section agent asks, once per Reference, **which Sections the 10 closest editor-filed References are in**,
tells the selector in a plain sentence ("8 of the 10 closest editor-filed References are in Security, 2 in Music."; added to the Reference's text in the decision
request, `reference_item(..., context_lines=...)`), and uses their agreement as a second condition for setting a Section.

**Who votes.** Only a Reference that is accepted, current and whose Section a **person** set: actor kind `human`, or none recorded (a Section filed with an accept before the
kind existed; the same rule as `person_owns_section`). A Section the cyclotron, an agent or a rule set never votes (`person_filed_section`), so the selector never
learns from itself. The Reference itself is never its own neighbour. Each neighbour votes with its similarity (a negative similarity weighs nothing); the Section's
**share** is its part of the total weight, and the **majority** is the Section with the largest share.

**How they are found.** One S3 Vectors query for the Reference's own summary vector (read back by key, no embedding call) among the accepted References of its corpus, asking for
the most one query returns (100). The index's metadata holds a Reference's status but not who set its Section, so the candidates' rows are read one at a time, nearest first, until 10
have a person's Section: a bounded number of point reads, never a scan. Nothing in the index changes. Callers that are not the site's own function (the section agent, the Section proof, the
commands) ask through the `referenceNeighbours` mutation of the site's data API, answered by the content-actions function, which already holds the index and its
grants; no caller needs the index ARN or an IAM grant of its own.

**The gate.** A Section is set automatically only when the selector's choice clears its learned threshold **and** equals the neighbours' majority with a share of at least
`SECTION_AGREEMENT_SHARE` (70%). Otherwise the Reference is left for an editor and the run ends `nothing` with the reason `neighbours_disagree` and the words ("the closest
editor-filed References favour Music (100% of their similarity-weighted vote), not Security", or "agree on Security with 55% of their similarity-weighted vote, below the 70% cut").
A Section the machine set earlier whose newest decision the neighbours no longer support is cleared by the machine, like any other no-longer-supported tag. When the Section is set,
`curationSectionReason` ends with the check ("Neighbour check: 8 of the 10 closest editor-filed References are in Security, 2 in Music. 87% of their similarity-weighted vote is for
Security, at or above the 70% cut where neighbours agreed with editors 96% of the time in the backtest (PPY-f41e27).").

**Where it cannot be asked** (no summary vector yet, fewer than 10 editor-filed References among the 100 nearest, a site whose data API has no `referenceNeighbours` yet, a failed
lookup) the answer is `available: false` with a code and the reason, never an empty result. The threshold alone then decides, exactly as before, and the Section's reason records
"Neighbour check: not available, <reason>."

**Where the numbers come from.** `SECTION_NEIGHBOUR_COUNT = 10` and `SECTION_AGREEMENT_SHARE = 0.7` are the measurements of the read-only backtest on Machines on Machines (Kanbus PPY-f41e27,
2026-12-13; 403 editor-filed References with a vector, leave-one-out): the 10 nearest editor-filed References' similarity-weighted majority matched the editor **84.6%** of the
time (the selector's own proof, on a different sample of 671, was 79.0%); at a share of at least 70% it matched **96.0%** (247 of 403); when all 10 agreed **100%** (81); below 70%
about **50%**. Nothing else is tuned. Caveats of that backtest: about 60% of References have a vector, most editor labels were placed on one day, and a Section with no editor placements
(Law and policy then) has no neighbours to vote for it.

**The Section proof reports it too.** `references prove-site-sections --apply` adds `selector.neighbourAgreement`: for each placed Reference, how often the majority of its
closest editor-filed neighbours (itself left out) matched the editor: overall, at or above the cut, below it, and when unanimous, with the References whose neighbours could not be asked counted apart by
reason. It is measured beside the selector's held-out decisions and changes none of them, so a site can see its own agreement at the cut and whether 96% holds there.

**Known limit.** The learned threshold comes from the proof's held-out selector decisions, which are made without the neighbour sentence, while the live decision includes it. The
second condition is the neighbours' own measured agreement, which does not depend on the sentence, so the combination is conservative, but the threshold itself is not re-measured with the sentence.
Putting the sentence into the proof's held-out targets (and the teaching examples' own neighbours) is a follow-up.

## Neighbour numbers on a vote (PPY-f41e27)

Whether a neighbour score predicts an editor's accept or reject beyond the Cyclotron's confidence could not be answered from history: every person rejection fell in the first week and the
features were not kept. So a **person's accept or reject** (a signed-in session, or a vote relayed under a person's delegation; never an agent's or a machine's) now records the neighbourhood it
was cast in, in the vote's `curationNeighbours` field (JSON, `reference-vote-neighbours/v1`, written by the `category-action` function with the vote's other details):

| | |
| --- | --- |
| `maxSimilarityAccepted`, `maxSimilarityRejected` | the highest similarity to a Reference the index holds as accepted, and as rejected (none when it holds none) |
| `knnAcceptedShare`, `knnCount` | the similarity-weighted accepted share of the 10 nearest decided References (accepted or rejected), none when fewer than 10 are decided |
| `cyclotronConfidence`, `cyclotronConfidenceDecidedAt` | the Reference's `predictedAcceptProbability` when the vote was cast, and when the Cyclotron decided it |
| `computedAt`, `scope` | when it was computed (at the vote, once) and what the neighbours are |

**Scope, honestly.** These come from the vectors alone (two queries and the stored vector), so the neighbours are the References the index holds as accepted or rejected, whoever decided them: a person's
decision cannot be told from a machine's there (the backtest used person-decided neighbours only). A later backtest can recompute the person-only variant from the stored vectors and the
decision times; what is recorded is what was known at the vote. A Reference keeps only its latest vote, so the field is the latest person vote's; a later vote of any other kind clears it.

If the lookup fails, times out (the vote waits for it at most 4 seconds, a latency budget, not a measurement), or the site has no index, the vote records `available: false` with the reason (and still the
confidence) and is never blocked. The numbers are read by `references show` as `reference.neighbours` for that Reference only. A missing record (or an older backend without the field) is `null`; a recorded lookup failure remains an object with `available: false` and its reason. The list and search outputs do not include it.

## What is recorded

The machine's Section is written by the site function's automatic lane of `setReferenceSection` (`decisionRelationId` and `machineReason`), in the
same fields a person's Section uses, so every reader treats it the same:

- `curationSectionId`: the Section.
- A Section the proof could not measure (fewer editor placements than `MINIMUM_EXAMPLES_FOR_SECTION_RECALL`, status `not-yet-provable` in the proof) is never set automatically: its decisions are left with that reason.
- The function treats a caller as a person only when it has a Cognito `sub`. An IAM caller (the CLI on `--auth iam`, the procedure runner) has a role-session `username` but no `sub`, and is authorized by its IAM policy, so it may use the automatic lane.
- `curationSectionUpdatedBy`: `auto:cyclotron` (the automatic accept's signature), `curationSectionUpdatedAt`: when.
- `curationSectionActorKind`: `cyclotron` (a person's choice records `human`, an operator's `agent`).
- `curationSectionReason`: the evidence, for example "Section set automatically by the site cyclotron's section selector (papyrus-relevance-sections,
  model version 3): 95.0% sure this belongs in Security, at or above the 95.0% learned from 60 held-out editor Section choices (the 40 at or above it
  agreed 100.0%, 95% lower bound 91.2%, target 90%; proof sections-1). An editor can change or clear it."
- `curationSectionDecisionRelationId`: the `site_decision_is` relation it acted on, which carries the label, the probabilities, the model version
  and fingerprint, the cyclotron id and the doctrine and teaching fingerprints.

The site function refuses a decision that is not this Reference's current section-selector decision, or that chose another Section. The vote
(status, note, the vote's actor kind, stars) is never touched, so nothing is re-handed-off to the relevance cyclotron.

An accept that names a Section now records the same provenance (`human` or `agent`), and a person setting the Section the machine chose makes it
theirs (`human`, no reason, no decision).

## Changing or clearing a machine Section

Exactly as for any Section: `papyrus references set-section --reference <lineage id> --section <name|slug|publication#slug>` or `--clear`
(or the MCP tool `reference_set_section`). That is a person's choice from then on, and the machine never changes it again.

## The public pages

The Videos and Findings pages (and every public reader of `curationSectionId`, such as the home page data) treat a machine Section and a person's
Section the same: the Section's label comes from the `NewsroomSection` record, and who set it is never published.

## When it runs

- **On accept: the section agent (every site, the same code).** A Reference becoming accepted, by a person, the automatic accept or an agent, is a change the
  Reference change feed turns into a wake for the `section` agent (`agent_definitions/core/section.yaml`, procedure `assign_section`,
  `papyrus_content/section_on_accept.py`). The wake names one Reference; the run decides it once with the site cyclotron's section selector and, when the site's rung
  for `section` allows it (`publish_soft`, the operation `references_section_assign`) and the confidence is at or above the learned threshold, sets the Section. It reads
  no partition, keeps no watermark and teaches nothing (the wake key `section|<lineage>|<version>|accepted` makes a repeated stream record one wake). At a lower rung
  (`observe`) it decides in a throwaway copy of the store and records what it would set. Epic PPY-fa51b5.
  A site is configured by data only, all found by the engine and none typed: its `NewsroomSection` records, its rung, and in its own bucket under
  `tenants/<tenant>/site/cyclotron/` its taught store (`state.tar.gz`) and its approved proof (`section-proof.json`). The cyclotron id is `site-sections-<tenant>`; the decision
  model, optimizer and review program are the engine's defaults; no doctrine is needed. What a site lacks, the run says and sets nothing: `no_learned_threshold` (no
  approved proof, or too few or too disagreeing editor choices), `no_store` (not taught yet), `store_out_of_date` (its Sections changed since it was taught),
  `fewer_than_two_sections`, `person_owns_section`, `below_threshold`, `neighbours_disagree`, `unchanged`.
  Setting a site up (a person or an agent in a person's session, once, and again when the Sections change):

  ```bash
  papyrus --site <site> --auth iam references prove-site-sections --proof-id sections-1 --corpus-key <corpus> --apply   # the selector's held-out evidence (model calls); saved as the site's approved proof
  papyrus --site <site> --auth iam references teach-site-sections --corpus-key <corpus>                                  # teach the store from people's choices; saved to the bucket
  papyrus --site <site> procedures set-rung --id section --rung publish_soft --reason "..." --apply                     # a person raises the rung; the agent starts at off
  papyrus --site <site> --auth iam references assign-sections-automatically --corpus-key <corpus> --dry-run             # the backfill, then without --dry-run
  ```
  The decision model's key (`TYPESAFE_API_KEY`) is the shared SecureString `/papyrus/shared/typesafe-api-key` in the cloud and the environment on a workstation.
- **The sweep.** `papyrus references decide-site-sections --apply` still teaches the site cyclotron, decides pending References, and then gives a Section to each Reference
  accepted (or given a new version) since its last completed pass, newest first, stopping at the stored watermark (`cyclotron-auto-section`
  KnowledgeRawPayload of the cyclotron). It is the by-hand pass for a workstation steering config; the agent replaces it for the cloud.
- **The backfill: `papyrus references assign-sections-automatically`.** The same pass on its own. Writes by default; `--dry-run` decides in a throwaway copy of
  the cyclotron store and prints what it would set, with the confidence, the top three Sections and the evidence, and writes nothing to the site,
  the bucket or the store; `--json` prints the same as JSON. Without a watermark (the first run) or with `--all` it reads the whole accepted
  partition (a named sweep); otherwise it starts after the last completed pass. It is idempotent (a Reference whose current decision it already
  applied is `unchanged`, and a decided version is never decided again) and resumable (an interrupted pass, for example at the daily decision
  cap, does not move the watermark, and the next pass repeats no decision and no write). `--doctrine` is required unless `--dry-run`, as for
  the sweep.

```bash
papyrus references prove-site-sections --proof-id sections-1 --apply --output proofs/sections-1.json   # the held-out evidence (model calls)
# name it in the steering config: siteCyclotron.autoSection.proofPath: proofs/sections-1.json
papyrus references assign-sections-automatically --doctrine <doctrine.yml> --dry-run        # what it would set; writes nothing
papyrus references assign-sections-automatically --doctrine <doctrine.yml>                  # the backfill
papyrus references decide-site-sections --apply --doctrine <doctrine.yml>  # each later pass: teach, decide, tag what was accepted since
```

## Configuration

```yaml
siteCyclotron:
  autoSection:
    enabled: true                       # default true
    precision: 0.9                      # the target agreement with editors; default 0.9
    proofPath: proofs/sections-1.json   # the approved cyclotron-section-proof/v1 report; without it nothing is set
```

The sweep and the command need a steering config with `relevanceCyclotron` and `siteCyclotron` blocks, the decision model's key in the environment,
and AWS credentials for the store snapshot in the private bucket, like `decide-site-sections`.

## Not yet built

- Stories as labelled data: a Story an editor filed in a Section, and the References it is `based_on`, would add labels where References have
  few.
- The console does not yet show who set a Section or offer a Section control; the CLI and the MCP tool do.
- Which choices prime a classifier (`src/papyrus_content/section_teaching_selection.py`): the engine accepts at most 200 primed examples per classifier and one decision request of at most 32,000 bytes, and every primed example is in each request, so a site with more placed choices than fit must choose. Teaching the live cyclotron and priming each proof fold choose through the same function: stratified by Section so every Section stays represented, newest choice first within a Section, dealt one per Section in turn, stopping at the count bound or at the longest run whose request the engine still accepts (room is left for a longer target). Teaching also takes back earlier primed choices the rule no longer selects. Neither bound is raised. The request holds the Section selector alone: the site cyclotron that teaches and decides has no `section-fit-*` classifiers, whose primed examples would count against the same request (ten Sections would never fit), and the proof's selector request is built from that same definition (`site_cyclotron.plan_for_one_classifier`).
- Teaching on a person's Section choice: the store is taught by `references teach-site-sections`, so a choice made after it is not learned until it is run again (PPY-f4a7c0).
- One threshold for all Sections: a Section the selector is worse at shares the threshold the others earn.
- Stories' star ratings as neighbour evidence (the stars of the Stories linked to the neighbours): the link and the ratings are not in the index and would cost reads per neighbour; not built.
- Neighbour numbers for the person-decided neighbours only on a vote (the index cannot say who decided), and the Section proof's held-out decisions made with the neighbour sentence.

The engine also caps the model requests of one run (`relevanceCyclotron.maxRequestsPerSweep`, 200 unless set). A pass over more candidates than that stops cleanly with `stoppedBecause: run request ceiling`: what it decided is kept, the watermark does not move, and the next pass carries on without repeating a decision or a write.
