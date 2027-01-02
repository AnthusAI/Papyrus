# The cycle

Part of the editorial-copyedit-cycle skill (`papyrus skills show editorial-copyedit-cycle`).

1. **Choose the articles.** For one draft, use the file you were given. For a
   pass over published work, list the newest items on the site (or as asked) and
   fetch each one's current version read-only:
   `scripts/fetch_current.py <outdir> <slug>…` writes `<slug>.md` (the
   `bodyMarkus`) and an `index.json` of lineage, current version id and stage.
   Keep these originals unchanged; edit copies.

2. **Check** (read-only):

   ```bash
   papyrus guidelines checks run --draft draft.md --section <section> > check.json
   ```

   The check runs everything a saved version gets, including the cross-story
   boilerplate check (a passage shared with another story on the site, policy
   `cross-story-boilerplate`). When the draft revises an existing story, add
   `--story <lineage>` so that story's own saved version is not reported as
   another story. A draft check with `--pack` has no site stories and does not
   run the boilerplate check; the output's `notRun` list says so.

   The draft is checked in the site's primary language unless you pass
   `--language` (`es-419`, `zh-Hans` ...); Humanus refuses a language it has no
   pack for instead of reading it as English.

   Each finding has `policyId`, `detectorId`, `severity` (`error`/`warn`/`info`),
   `status` (`violation`, or `review` when the model is unsure), `message`,
   `excerpt`, `span` (UTF-16 offsets) and, for judgment policies, `probability`.
   **Read `lanes`.** `classifier.detectors: 0` means the site has no judgment
   policies, so voice, claims and accuracy questions were not asked at all. Say
   so instead of reporting a clean result, and offer to draft judgment policies
   (step 7).

3. **Triage.** Rule lanes over-report on technical, data-heavy prose. Before
   showing anything to a person, drop findings that are:
   - terms of art the article defines, flagged as vocabulary;
   - inside quotations, code, URLs, link targets or worked examples;
   - contractions that cannot happen (a phrase ending a sentence: "as it is",
     "how sure it is"), or matches of the wrong sense ("there" as a place,
     "let us" meaning "allowed us");
   - passive voice where the actor is unknown or deliberately left out;
   - generic repetition, missing-attribution or certainty detectors firing on
     numbers the article itself measured.
   Keep: house voice and banned phrases, intensifiers and filler, passive voice
   where the actor is "we" and known, and judgment violations. When you drop a
   whole class, report the counts **and propose the policy change that would stop
   it next time**: an `exceptions` entry for a term of art, a severity change, or a
   narrower judgment question. That's how site knowledge reaches the policies
   instead of staying in one agent's head. A person approves policy changes.

   A `hedging` finding is never fixed by deletion alone. Ask whether the claim the
   sentence protects is true as written. If it is, cut the disclaimer. If it is
   not, rework the claim until it is. Leave a negative fact that is the point of
   its sentence ("the court did not rule on the contract").

4. **Suggest** for the findings worth fixing, or for any passage:

   ```bash
   papyrus guidelines rewrites suggest --draft draft.md --finding-id f-0123456789abcdef --note "shorter"
   papyrus guidelines rewrites suggest --draft draft.md --select "Exact passage from the draft."
   ```

   The finding must come from the unchanged draft. A finding is rewritten as
   its whole sentence. Options never add facts; `factVerificationRequired: true`
   means an option changes a claim. If suggestions are unavailable, you may write
   options yourself from each policy's rewrite guidance. Say that you did.

5. **Choose.** Show a table (article, current text, proposed text) and apply
   only what the person accepts. Do not resolve `review` findings on your own.
   The person may approve a class of fix ("every present-tense production claim,
   in past tense"). Apply that class, then show the result.

6. **Apply and check again.** Make exact-string replacements on the copies,
   each asserted to match exactly once, so a drifted original fails loudly.
   Re-run both lanes on the copies: the targeted findings should be gone and
   nothing new should appear. Finding ids stay the same for unchanged sentences.
   Re-read every sentence whose tense or subject you changed, for agreement.

7. **Judgment policies a site lacks.** Propose them; do not keep them in a
   skill or a repository. Write a Humanus `policy-pack-v1` file with
   `lane: classifier` detectors (one yes/no question per policy, sentence scope,
   `threshold` 0.8, `reviewAt` 0.5), or draft questions with
   `humanus draft-questions`. Try it locally with
   `humanus check --draft draft.md --pack candidate.json --language en` (the pack needs
   `language` too) and show the person the
   hits. Only after approval, add it to the site:
   `papyrus guidelines add-policies --file candidate.json --dry-run` (command line only), then without
   `--dry-run`.
