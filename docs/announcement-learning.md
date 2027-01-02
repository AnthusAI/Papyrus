# Announcements learn from a person's edits

When a person rewrites how something is announced, later announcements change, and never silently. Design: [always-on agents architecture](design/always-on-agents-architecture.md), epic O (PPY-f51641), sections 16.1 to 16.7. The records are the Deliveries of [announcement records](announcement-records.md).

Three layers, each needing a person:

| Layer | What it is | How it starts | Effect on the drafter |
| --- | --- | --- | --- |
| Candidate | An edit with no scope chosen | `announcements example DELIVERY` with no scope | None. Listed for an admin. |
| Example | An edit a person gave a scope wider than "just this one" | `announcements example DELIVERY --scope channel` | Loaded for that scope, newest first. |
| Guideline | A guideline file with `learnedFrom` naming the Deliveries | Proposed by the learner, accepted by an admin | Read like any guideline. |

## Recording an edit (slice O1, PPY-627bbc)

`delivery_examples.Examples.record` writes a few short fields on the Delivery, once:

- `machineVersion`: the machine's draft the person worked from (the newest machine-owned version at or before the final one).
- the final version is not stored: it is the version that went out (the newest sent attempt's `version`) or the `preferredVersion` a person saved after it. The difference between the two stored versions is computed when needed, never stored again.
- `exampleScope`: `this_one`, `channel`, `kind` (this kind of Announcement on this channel) or `publication`; `exampleState`: `candidate`, `active`, `declined` (a person chose "just this one"); `exampleAt`.
- `exampleKey`: the partition an active example is read from (`publication`, `channel:<channel>`, `kind:<channel>:<kind>`), present only while the example is active, so the drafter reads examples through one sparse index and never scans.
- the person's one-line reason is the Delivery's S3 file `reason`; the catalog row never holds it. A reason goes with a scope.

Rules: a person or an agent in their session records; a Delivery that has not gone out and has no preferred version has nothing to record; an unedited send records nothing (no block of the final version is a person's); recording the same answer twice changes nothing; a candidate or a declined edit is given a scope by recording again; an active example is not recorded again with another scope until it is turned off.

Operation: `announcements_example` (`papyrus announcements examples create DELIVERY [--scope S] [--reason TEXT]`). Specs: `delivery-edit-capture.feature`, `delivery_examples_test.py`.

## Channel guidelines (PPY-9c6b89)

A rule file may be scoped to a channel: `scope: channel/x` (or `channel/linkedin`, `channel/email`) in the publication's or a section's set of writing guidelines, for the craft of that network (hook, length, links, tags,
tone, image shape). `resolve_guidelines(..., channel="x")` (`papyrus guidelines resolve --kind writing --channel x`) lays in the rules scoped to that channel and leaves out every other channel's; with no channel it
reads none of them. A field file stays in its own set's scope. The X drafter resolves for `x`, so it reads `channel/x` and the publication's and section's rules; the offline checker reads the same files
(`papyrus guidelines files check --scope channel/x`). A channel rule is laid like any rule file: it adds, and a rule whose name an earlier layer already has is left out with the warning `rule_file_shadowed`, so nothing is
loosened. Specs: `guidelines-channel-layering.feature`.
## A preferred version: teach without sending again (slice O2, PPY-75a314)

After a Delivery went out (or while an attempt is open) a person saves how it should have read as the next version, flagged `preferred` and named in `preferredVersion`. It is never sent and
changes no public text (the version that went out stays `sendable`, the state stays `sent`, no attempt is added). `announcements_preferred` (`papyrus announcements set-preferred-version DELIVERY --replaces N --text T [--scope S] [--reason R]`)
saves it and, when a scope is given, records the example in the same step; with none it is a candidate. A person or an agent in their session may; a machine's redraft of a sent Delivery is refused. A save names the version it replaces
like every save (`stale_version`), and a Delivery that has not gone out has no preferred version (`constraint_conflict`: edit it).

**Teaching and correcting are separate choices.** Saving a preferred version corrects nothing. To also correct the public post a person runs `papyrus announcements correct` with the words, which makes the superseding Delivery
where the channel can delete the old post ([correction](announcement-records.md)); the example on the old Delivery stays.

Specs: `delivery-preferred-version.feature`.

## Examples reach the drafter, and every draft names what it read (slice O3, PPY-d99bd0)

`learned_examples.load(deliveries, channel=, kind=, budget=)` reads the **active** examples for the draft: the partitions `publication`, `channel:<channel>` and `kind:<channel>:<kind>` of the sparse
index `listDeliveriesByExampleKeyAndExampleAt` (`deliveriesByExample`), merged newest first, until the character budget (the context pack's default, `DEFAULT_MAX_CHARACTERS`) is spent; older
ones are left out and counted (`dropped`). Each is the machine's version beside the person's and, when given, the reason (S3 file `reason`). It goes into the drafter's prompt after the guidelines, so a
guideline still outranks an example. Nothing is scanned: `exampleKey` is cleared by `Examples.stop(..., OFF | ABSORBED, by=, why=)`, so an example a person turned off, or one an accepted guideline was
made from (absorbed, slice O4), is no longer in the index and is not loaded. A candidate and a "just this one" never had a key.

Each draft records what it read in the `inputs` line of its checks (`x_announce.inputs_of`): the guideline layers (scope, item id, version, content hash) and the example Deliveries. A blocked draft is
drafted again when the Story, the guidelines or the examples change. `papyrus announcements explain --delivery DELIVERY` prints it (`explain.explain_delivery`), with whether each example is still on.

The index is its own schema change: it ships in a release of its own.

Specs: `drafter-examples.feature`, `learned_examples_test.py`.

## Learned rules: proposed, accepted by an admin, retired at any time (slice O4, PPY-a7174b)

A rule the drafter learned from more than one edit is a **LearnedRule**, a record of its own and not a kind of Proposal. The rules are one admin-only site document (`learned_rules`, every
version kept with who, when and why, like the list settings), written only through the site's agent-policy function, so the first slice changes no deployed schema. A rule has a channel and a
kind (`*` for all), its words (at most 600 characters), a severity of `guidance` or `warn` (never `error`: a learned rule is only ever prompt text, so it cannot refuse a post or loosen a
floor, which are code no rule reaches), the Deliveries that show it and any that argue against it, a state and a history.

| State | Effect on the drafter | Moves on by |
| --- | --- | --- |
| proposed | None | An admin accepts or rejects it. |
| accepted | It is a rule file in the writing guidelines (`learned-<id>/GUIDELINE.md`, scope `channel/<name>`), so the drafter for its channel reads it with the other rules. | An admin retires it, at any time. |
| rejected | None. Remembered: the same words (the rule id is a hash of channel, kind and words) are not proposed again unless a Delivery not seen before shows them. | A proposal with new evidence returns it to proposed. |
| retired | None: the next guideline version no longer holds the file. Drafts already made keep their text. | Nothing. |

`announcements learned show|propose|accept|reject|retire` are on the one operation table, so the command line and the hosted tools match. Showing is open to any agent, proposing to any agent
or person, and accepting, rejecting and retiring to an admin (a person, or an agent in that admin's session; an unattended run is told `human_required`).

**One source.** Accepting a rule saves a new version of the writing guidelines with one more rule file (`learned_rule_guidelines.put`), and retiring saves another without it; the rule's history
records the guideline version of each. The drafter reads the guidelines and nothing else, so a rule never counts twice, a draft's `inputs` line already names the guideline version it read, and
undoing an accept is restoring the version before it (slice O5). A rule file is `guidance` or `warn` with no `avoid` or `pattern`, so it is words for the writer and never a check. The rule's
channel is the file's scope; its kind cannot be said in a guideline's scope, so a rule applies to every kind of announcement on its channel (`*` is the whole publication). Accepting needs
writing guidelines to exist, and the write is the admin's own, as `guidelines save-revision` is.

## The learner proposes rules (slice O4, PPY-a7174b)

`announcements learned learn` (`rule_learner.learn`) reads the examples people recorded (`learned_examples.load`) and the account's newest sent posts that no person changed
(`rule_learner.approved_unchanged`, read through the account index back to the oldest edit being learned from), and asks the model for candidate rules. It only proposes:

- **One edit with no stated reason proposes nothing**, and the model is not asked. A rule needs a repeated change (two or more edits that agree) or an edit a person explained.
- **Evidence for and against.** Each candidate is tested against the approved posts: the model lists the ones the rule would have changed, and they are stored as `against` beside the edits that support it.
- **A rule more approved posts argue against than edits support is not proposed**; the run says why in `skipped`.
- A rule an admin rejected is proposed again only if an edit not seen before supports it (the store's rule).

The run reads every active example (the drafter's own character budget limits that) and proposes every rule that passes. Nothing it proposes has any effect until an admin accepts it. Specs: `learned-guidelines.feature`, `rule_learner_test.py`.

Specs for the rules: `learned-guidelines.feature`, `learned_rules_test.py`, `learned_rule_handlers_test.py`.

## Seeing, judging and undoing what was learned (slice O5, PPY-e705a8)

`announcements learned list` shows everything the drafter has learned for a channel: the active examples (read through the sparse `deliveriesByExample` index, with who recorded each, when and why) and the
learned rules in force or retired. Each carries its **health**: of the drafts written under it, how many were sent as the machine wrote them, how many a person changed, and how many have not gone out.
Nothing is kept: the account's Deliveries are read newest first through the account index, back to the oldest item listed, so the read is bounded by how long the oldest item has been in force and by no
number (`learned_overview.health_of`). A draft is under an example when its recorded inputs name the example's Delivery, and under a rule when the writing guideline version it recorded held the rule's file
(from the accept's and the retire's `guidelineVersion` in the rule's history). A Delivery with no recorded inputs was written before drafts recorded what they read, and is under nothing.

`announcements examples stop DELIVERY --reason ...` turns an example off (`Examples.stop`, a person's decision); `announcements learned retire RULE --reason ...` saves a guideline version without the
rule. Both take effect at the next draft and are recorded with who and why. The page for these is **What the drafter learned** at `/newsroom/announcements/learned`, linked from the Announcements page. It lists what waits for a decision, the rules and examples the drafter reads
now with their health, and what was switched off or rejected; every change asks why. Only an admin reads or changes it. The browser reaches the same operations through the announcements door of
the image-service function (`learned_door.py`): the reads run there, and accept, reject and retire invoke the agent-policy function, the only writer of the rules document, with the signed-in
identity. The commands of PR 3020 could not run on a deployed site before the door and its grants existed (`site-document-grants.json` holds the one list of bucket paths and AppSync fields that
both functions' roles and the tests read). A retry after a failed rules change finishes the job and does not write a second guideline version.

Specs: `learned-undo.feature`, `learned_rule_handlers_test.py`, `learned_door_test.py`, `learned_rules_grants_test.py`, `newsroom-learned-rules.feature`.

## A later edit against a learned rule proposes narrowing it (slice O6, PPY-c1cbf1)

`announcements learned learn` also holds each accepted rule to the evidence that made it (`rule_learner.review`). The drafts written under a rule that a person then changed (the same read as the
health, `learned_overview.drafts_under`) are shown to the model beside the rule, which says whether they undo what it asked, and if so how to narrow it or whether to retire it.

- **One proposal for a rule.** A change proposal is a learned rule record of its own (`change-<hash of the rule's id>`, `targets` the rule, `change` of `narrow` or `retire`, the edits as `evidence`). A later
  contradiction adds its edits to the open proposal and says so in its history instead of opening another; one an admin rejected returns only with an edit not seen before.
- **Nothing changes until an admin accepts.** Accepting a narrowing replaces the old rule's file with the narrower one's in **one** guideline version (`learned_rule_guidelines.replace`), so a draft never
  reads both or neither, and retires the old rule in the same decision. Accepting a retirement removes the old rule's file. Both name the guideline version in the histories.
- Only an accepted rule is narrowed or retired this way. A narrowed rule is an ordinary accepted rule and is held to the same test.

Specs: `learned-contradiction.feature`, `learned_rule_handlers_test.py`.

## Who can change what the drafter reads

Only an admin's accept puts a rule file into the writing guidelines, and only an admin's retire, or an accepted narrowing or retirement, takes one out. The handler checks the caller is an admin (the
signed-in token's group, or the operator credentials) **before** it writes anything, and the site's function checks it again for every change to the rules; an editor or an unattended agent is told
`not_authorized` and nothing is saved. The guideline is saved first and the rule's state second, so a failure between the two says the guidelines were already saved and the same command again finishes
it (an accept finds the file already there; a narrowing whose old rule is not yet retired is finished). A rejection also takes out any file a failed accept left behind, so a rule that is not
`accepted` is never in force. A change proposal that was accepted is not reopened by a later edit, and a rule's folder is named from its whole id.
