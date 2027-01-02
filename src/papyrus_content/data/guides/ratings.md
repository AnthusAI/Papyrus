# Ratings and stars

Rate a Story or a Reference from 1 to 5 stars, suggest stars for a Story nobody has rated, confirm a suggestion, and know whose decision wins. Stars set how a Story is ranked and drawn, and three stars is the minimum for anything on a public page or in a notification.

## Set and clear a rating

A rating is 1 to 5. Read the record first: `show` prints the `--version-id` and `--revision` a rating must quote, and a stale pair is refused.

```
papyrus stories show story-1
papyrus stories set-rating story-1 --version-id v-3 --revision 2026-12-07T10:00:00Z --stars 4
papyrus stories clear-rating story-1 --version-id v-3 --revision 2026-12-07T10:00:00Z
papyrus references set-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --stars 4
papyrus references clear-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z
```

- A rating from a signed-in session is recorded as that person, with a plain note on how: `NAME via cli`, and `NAME via cli (AGENT)` when the agent that typed it passes `--agent AGENT` to `stories set-rating`. `--dry-run` on `stories set-rating` checks the version and revision and says what would change without writing.
- An agent working in a signed-in session on the hosted tools is recorded as that agent (`agent:<id>`), never as a person's judgement.
- There is no star value for "none": `clear-rating` removes a rating. Clearing never changes a Reference's status.
- `references create URL --title T --rationale W` approves a new source at once and takes `--stars` and `--section` too.

## A rating approves a Reference

Rating a Reference accepts it, in the same write, as the person who rated: a star on a pending, rejected or archived Reference accepts it; a star on an acceptance the router or an agent made confirms it as that person's and keeps its section; a person's own acceptance is left as it was. `clear-rating` leaves the status alone.

An agent's star on the hosted tools is an agent decision. It accepts a pending or archived Reference, or one a machine rejected, and leaves any acceptance as it was. It never overrides a rejection a person made: the rating is saved and the Reference stays rejected. A person's own star accepts it again. So does an agent's star that records who asked for it (`--on-instruction-of NAME --quote WORDS`, both optional): it is that person's star, and the acceptance it makes counts as theirs.

## An unattended agent suggests, a signed-in editor decides

An agent signed in as an editor rates exactly as that editor may: `set-rating` and `rating confirm` work for it, and the rating is recorded as the agent. An unattended run under the site's agent policy (the rating agent on its schedule) never writes a rating, at any rung; it suggests stars for a Story nobody has rated, and a signed-in editor, a person or an agent in that person's session, decides:

```
papyrus stories rating suggest story-1 --stars 3
papyrus stories rating confirm story-1
papyrus stories rating confirm story-1 --stars 4
```

- `suggest-rating` takes 3 or 4, or 5 for a five-star candidate. The suggestion sits beside the rating and is never the rating. A Story somebody has rated is refused, because a person's rating always wins.
- `confirm-rating` makes the suggested stars the person's rating, or `--stars N` gives other stars instead. A person, or an agent in a signed-in session, may confirm; an unattended run is refused with `not_authorized`. A Story with no suggestion has nothing to confirm (rate it with `set-rating`), and one that is already rated is refused (rate it again with `set-rating` to change it).
- The rating agent that does this on its own (`rate`) reads the published Stories nobody has rated and asks one question about each. **Three stars is the default**: a sound Story that does what the publication publishes. Four only when the Story is clearly better than the usual one, in the reporting, the evidence or the writing. Five is never a rating an unattended run gives; it flags a five-star candidate for a signed-in editor, and is used sparingly. It never suggests one or two stars. What it may write is the site's agent policy: at `observe` it records what it would suggest and writes nothing.
- `raise-rating-review` puts a day's suggestions in front of people as one review request, "N ratings suggested, M five-star candidates". A second run the same day adds its Stories to the review while it is open, and never raises a second one. Each row is answered in the console: use the suggested stars, choose others, or leave it. It takes `--day YYYY-MM-DD`, the suggestions in a JSON file named by `--input-file PATH` (a list of `{story, title, stars, reason}`), and `--dry-run`.

```sh
papyrus stories raise-rating-review --day 2026-12-08 --input-file suggestions.json --dry-run  # (command line only)
```

## What a good Story is: the quality rubric

The star suggestion is not one prompt for the whole site. It is a learned decision for each Story type, and it starts from the rubric the site's people write: one text for each Story type, and one site-wide text for every type that has none of its own. The text is put in front of what the decision learns from people's ratings, and what it learns never rewrites it.

```
papyrus stories quality show
papyrus stories quality show --type release
papyrus stories quality set-rubric --type release --text "A release note names what changed and what it breaks." --reason "First rubric" --version-id none
papyrus stories quality set-rubric --text "A Story reports something a reader can check." --reason "Site-wide" --version-id VERSION_ID
papyrus stories quality set-rubric --type release --clear --reason "Use the site-wide one" --version-id VERSION_ID
```

- `show` prints the rubric that governs a type (its own, else the site-wide one; the scope says which) and the `--version-id` the next `set-rubric` must quote (`none` for the first). A stale one is refused: read it again.
- Only an admin saves, or an agent acting for one in the admin's signed-in session. The next suggestion for that type uses the new text at once, and the type's track record says it was measured before the change until the proof is run again.
- A suggestion is always made, with the type's track record in its reason ("agreed with your ratings 7 of 10 times so far", or "no track record yet" when no proof measured the type). The guidance, in order, is the mission and policy, the writing guidelines, then the rubric, and the Story's Section guidelines go with the Story. Measure with `papyrus --auth iam stories quality teach` (command line only) and `papyrus --auth iam stories quality prove --proof-id ID --apply` (command line only), a dry run without `--apply`.

## Whose decision wins

- A person's rating always wins over a suggestion: none is written beside it, and confirming one is a person's or a signed-in agent's decision.
- A person's rejection of a Reference wins over an agent's star.
- A person's own acceptance of a Reference is never overwritten by a star.
- A model's prediction (the Cyclotron's confidence or predicted accept probability, the "recommended" status) is not a rating and never counts as one, however high.

## What stars do

- Lists rank by stars and freshness together; Stories and References rated 1 or 2 stars come after unrated ones (`papyrus stories list`, `references list`, with `--min-stars` to filter).
- On a site that sets `quality.floorStars` in `projection.json` (3 when the block has no number), an item appears on a public page, feed, sitemap or notification only when its effective human rating is at or above the floor. An unrated Story keeps its page and address but is not listed. Announcements refuse anything under three stars, and a five counts only when a person gave it.
- A site that turns on `publishRequiresRating` makes the `rated` step of the Story procedure require a rating recorded by a person; a model's prediction never counts (`papyrus guide checks`).
- A translation has no rating of its own.
- Stars are private: no public page, feed or data file carries a star count, only the effect of one.
