# Story quality suggestions (PPY-d1e586)

Different publications have different ideas of what a good Story is, and one publication has very different kinds of Story (an article, a post, a release note), each good in its own
way. The rating agent's star suggestion (three, four, or a five-star candidate for a person) is therefore not one prompt for the whole site: it is a learned decision for each site
**and** each Story type, that starts from what the site's people wrote down and grows from how they rate.

Code: `src/papyrus_content/guidelines/quality_rubric.py` (the rubric document), `src/papyrus_content/staff_guidelines.py` (`quality_rubric_show`, `quality_rubric_set`),
`src/papyrus_content/command_registry.py`, `src/papyrus_content/grammar/stories_extra.py`.
Decision, proof and teaching: `src/papyrus_content/story_quality_{cyclotron,teach,proof,decision,cli}.py`, `src/papyrus_content/rating_agent.py`.
Specs: `features_backend/stories/quality-rubric.feature`, `features_backend/agents/story-quality-cyclotron.feature`, `features_backend/agents/rating-agreement.feature` (agreement by type), `src/papyrus_content/story_quality_test.py`.

## The quality rubric: what a person writes

A site's quality rubric is the text that says what a good Story is on this site: one text for each Story type, and one site-wide text for every type that has none of its own. It is
versioned editorial guidance in the database, a publication-only guideline kind called `quality-rubric` (document: `rubric` for the site-wide text, `types` for an object of Story type to
text), saved and read like the other site rules, so it has a version history, a stale-version guard and a record of who changed it.

```
papyrus stories quality show                       # the site-wide rubric and every type's, and the version-id to quote
papyrus stories quality show --type release        # the rubric that governs a type: its own, else the site-wide one (scope type or site)
papyrus stories quality set-rubric --type release --text "A release note names what changed and what it breaks." --reason "First rubric" --version-id none
papyrus stories quality set-rubric --text "A Story reports something a reader can check." --reason "Site-wide" --version-id <version-id>
papyrus stories quality set-rubric --type release --clear --reason "Use the site-wide one" --version-id <version-id>
```

The same two commands are on the hosted tools (`papyrus` for the read, `papyrus_write` for the write), because the command line and the tools share one command registry. Only an admin
saves, or an agent acting for one in the admin's signed-in session. `--type` must be a Story type name (the site's own list is checked where its `projection.json` can be read); the engine
has no list of types, and a site's types are whatever Story types it has.

`papyrus guidelines save-revision --kind quality-rubric` writes the same document directly. The admin text box beside the mission and policy is a layout change that needs a local preview
before release; it is filed as a follow-up story (PPY-0d690a) and is not part of this work.

## Where it goes: in front of the learned rubric, never rewritten

The text goes into the decision through the mechanism every database editorial guidance already uses (`editorial_model_context.py`: `effective_rubric` and `ContextualDecisionModel`). On every
decision request the rubric's current text is read again and put ahead of the Cyclotron's learned rubric:

> Current database editorial guidance governs this classifier. Surface conflicts with supplementary learned criteria. ... Supplementary learned criteria: ...

so an edit takes effect on the next decision, its hash is part of the decided item's identity, and the optimizer, which rewrites only the learned rubric, can never change what a person wrote.

## One decision for each site and Story type

A Story type's decision is a [Cyclotron](cyclotron-priming.md) with one classifier, `story-quality-<type>`, whose labels are `three`, `four` and `five` (the last is a five-star candidate: a
machine never gives five). It is built the way the Section selector of the [site cyclotron](cyclotron-priming.md#site-cyclotron-a-classifier-per-section) is, and shares its engine: the same decision
model, optimizer and review program, the same store and snapshot handling, the same bounded teaching selection and the same proof machinery. What is per site is configuration and data, found from the
site's identity and never typed: there is no per-site code and no list of types in the engine. A type is whatever Story type a person rated (`type` on the Story, `storyTypes` in the site's
`projection.json`), and its classifier is made from that.

- **Store and proof, in the site's own bucket**, beside the Section cyclotron's, one folder for each type: `s3://<site bucket>/tenants/<tenant>/site/cyclotron/quality/<type>/state.tar.gz`
  (the store) and `.../proof.json` (the proof).
- **Guidance.** The decision's guidance is, in this order, the publication's mission and policy, the site's writing guidelines (alignment with them is a key factor; the whole resolved publication document, voice, audience, rules and all), then the site's quality rubric for the type (else the site-wide one), put in front of the learned rubric by
  `ContextualDecisionModel`. The learned rubric starts neutral (`story_quality_cyclotron.seed_rubric`) and grows from the ratings and comments as supplementary criteria.
- **Section context.** The Story being decided carries its Section, when it has one, with the Section's mission, policy, assignment guidance and kill criteria, so alignment with them counts. A
  Story that teaches, or is held out to prove, carries the Section's name only, so a request holds many examples and one Section's guidance once.
- **What it reads of a Story** is its type, title, deck, Section and the first words of the body (`BODY_EXCERPT_CHARACTERS`, a twentieth of the engine's request budget, so a request has room for
  about twenty examples and the Story being decided).

## What it learns from: people's ratings and comments, and nothing else

`story_quality_cyclotron.person_rated_stories` reads the published head partition (the `itemsByHeadStageForQuality` index, one page at a time) and keeps a published Story only when a
**person** rated it three, four or five stars. It is never taught from:

- a rating an agent wrote (a label that starts `agent:` or `automation:`; a person's rating made through an agent, `NAME via cli (AGENT)`, is the person's),
- the agent's own suggestions (a suggestion is not a rating),
- a rating under three stars (the decision answers three, four or five; a Story under three stars should not have been published),
- a translation, which is judged through its original.

**Comments.** A rating on a Story carries no comment field today, so the comments are what people wrote about the Story: the notes (`note` and `editor_note`) staff left in the Story's conversation,
read through the thread and message indexes. They go with the rating as the explanation of a review or the context of a priming example.

`papyrus --auth iam stories quality teach [--type T]` teaches each type's store and saves it to the bucket. A Story the cyclotron had already decided (the agent suggested, then a person rated) is
**reviewed**: the person's stars are the label of that decision, so the optimizer learns from the agreement or disagreement itself. A Story it never decided is a **priming example**, chosen by the
shared bounded selection (every star level represented, newest rating first, within the engine's count and request-size bounds). Teaching the same ratings again changes nothing; a person who
changes a rating replaces what taught the old one. The agent only decides: it never reads ratings, so teaching is a setup step, run again after people have rated more Stories.

## The proof is a track record, not a gate

`papyrus --auth iam stories quality prove --proof-id ID [--type T] [--apply]` measures each type against held-out person ratings (dry run by default; it lists what is provable and calls no model).
Every person-rated Story of the type is held out exactly once, taught only by the ratings outside its own fold, and decided behind the type's guidance (mission, policy, writing guidelines, rubric), with and without that teaching. The report
(`cyclotron-story-quality-proof/v1`) says how often the decision matched the person overall, **for each star level and for each Section**, the majority-answer rate to compare it with, the guidance hash
and the decision model it measured. It holds aggregate numbers only: no Story text, no comment, no name.

A type with fewer than 10 person-rated Stories, or where fewer than two star levels have at least two Stories each, is `not-yet-provable`: the report gives the reason and no numbers.

**A suggestion is always made** (Ryan, 2026-12-13). There is no agreement target, no learned confidence cutoff and no "no suggestion without a proof". The proof is shown beside every
suggestion instead (`story_quality_proof.track_record`): the reason of the suggestion ends with how often the decision agreed with held-out person ratings of that type,
*"Suggested: 4 stars ... agreed with your ratings 7 of 10 times so far"*, or *"no track record yet"* when no proof measured the type (too few ratings, or none run). A proof run before the quality
rubric, writing guidelines, mission or policy changed, or with another decision model, still speaks and says so in brackets ("measured before the quality rubric, writing guidelines, mission or
policy changed"); run `stories quality prove` again to bring it up to date. A type nobody has taught is decided from the guidance alone.

**Where the track record goes.** Into the suggestion's `reason` and, as data, `trackRecord` (`text`, `agreed`, `decided`, `proofId`, `note`) on the run record's proposal and on each written suggestion. The
reason is the text the existing surfaces already show: the daily review's row for the Story, the run record (CLI and MCP `procedures` runs), and the undo list. The Story's own suggestion fields store
only stars, who, when and the run (a new field would be a schema change), so the editor's suggestion beside the rating does not show it yet: **UI follow-up for Ryan's preview**, below.

The only Stories the agent lists without a suggestion are those the decision cannot judge: a Story with no type (`no_story_type`), and a Story whose rating taught the store and was since cleared
(`taught_from_a_rating`, until the next `stories quality teach`). A run that suggested for none of them ends `nothing` with the reason `not_suggested`.

## The rate agent

The agent reads the site's writing guidelines through the gate first (`guidelines_resolve`, allowed from observe), so the run record shows the read; the decision resolves the same layers itself for its guidance.

`agent_definitions/core/rate.yaml`, procedure `rate_items`, operation `ratings_suggest`: unchanged contract. It suggests, never rates, never gives five itself (a five is a candidate for a person), only
beside the rating of a Story nobody has rated, only at a rung that allows it. What changed is how the stars are decided: `rating_agent.Services.judge` is now `QualityDecider`
(`story_quality_decision.py`): it always suggests, with the type's track record, opens a type's store the first time a Story of that type is met, decides each Story once (the cyclotron keeps the decision of an unchanged Story), reports each
call's tokens to the run under the definition's tier, and, at a rung that allows writes, holds the store's Assignment claim and saves the store back to the bucket so the next rating of that Story is a
review of this decision. At a rung that does not, it decides in a throwaway copy and keeps nothing.

## Agreement, by type and Section

Two reports, both read from indexes:

- **Measured on held-out ratings:** the proof's `result.withTeaching` and `result.bySection` for each type, as above; the same numbers are the track record beside each suggestion.
- **After suggesting:** `rating_agreement.report` (the agent's evidence): of the Stories the agent suggested for that a person then rated, how many kept the suggestion, with the 95% interval, overall,
  `byType` and `bySection`.

## Not built yet

- Showing the track record in the editor beside a Story's suggested stars (a new place in the console, so a layout change that needs Ryan's local preview; the data is on the run record and in the review reason today).
- The admin text box beside the mission and policy (PPY-0d690a), pending Ryan's local preview.
- Teaching on each rating as it happens (a `rated` wake) so the store never waits for `stories quality teach`.
- Whether the relevance cyclotron should move to the same per-site storage (open for Ryan).
