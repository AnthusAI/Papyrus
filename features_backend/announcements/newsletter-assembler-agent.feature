Feature: The newsletter assembler agent fills the coming issue on its wakes
  The assembly library (newsletter-assembly.feature) can fill an issue's slots, but nothing called it on a real wake. The assembler is an always-on agent that does. The engine
  ships its definition: it listens for the two changes that make a Story qualify, a Story entering the published stage and a published Story's rating changing, from the Item
  change feed through the site's wake queue, and for nothing else. It is a paid step that waits for the site's quiet window, and its definition says that all of its wakes are
  one timer for the agent, because its run reads every Story that qualified and not the one that woke it. So ten Stories going live in a minute are one wake, and one run fills
  the coming issue of each periodic list (over the Delivery's words, or the issue Story's when the list's working document is a Story, list-working-document.feature): the issue for the list's next send time, made once under the same once-only key the list's own
  tick uses, with the Stories that qualified since the list's last sent issue, best rated first. An editor's slots and removals stand, a Story already in the issue is not added
  twice, an entry the machine wrote is written again when its Story's headline, summary, rating or cover changed, and a paused agent starts no run at all. It never approves, locks or sends an issue.

  # --- the definition ---------------------------------------------------------------------------------------------------------------------------

  Scenario: The engine ships the assembler agent definition
    When the engine's core definitions are validated
    Then the set is accepted
    And the core set holds the definition "assembler" for the responsibility "newsletter"
    And the definition "assembler" names the procedure "assemble_issue"
    And the procedure "assemble_issue" is registered with its file

  Scenario: It listens for a Story going live, a rating change and a Story's retirement, and for nothing else
    When the engine's core definitions are validated
    Then the assembler listens for a published Story's page going live, its rating changing and a Story's retirement, and for nothing else

  Scenario: It is one timer for the agent, one run at a time, and paid
    When the engine's core definitions are validated
    Then the definition "assembler" runs one at a time by "agent"
    And the definition "assembler" folds all of its wakes on "agent"
    And the definition "assembler" is paid and safe to repeat
    And the definition "assembler" has the tier "work"

  Scenario: It may not touch a person's slots, the floor, a link, or the send
    When the engine's core definitions are validated
    Then the definition "assembler" must never "Change or remove a slot a person rewrote"
    And the definition "assembler" must never "Put a Story rated under three stars in an issue"
    And the definition "assembler" must never "Write a link into a blurb"
    And the definition "assembler" must never "Approve, lock, release or send an issue"
    And the definition "assembler" names no rung, pause, budget or model
    And every operation of the definition "assembler" is named at the lowest rung the operation table allows

  # --- repeated Story changes fold into one wake ------------------------------------------------------------------------------------------------

  Scenario: Ten Stories going live in a minute are one wake, not ten
    Given the site "sample" with its wake gate
    And the engine's assembler agent listens through the gate
    And the owner has set the quiet window to 30 minutes after an agent and 5 minutes after a person
    When a person publishes 10 Stories, 6 seconds apart from "2026-11-17T09:00:00Z"
    Then the gate queue holds 0 wakes for the agent "assembler"
    And the site's wait timers hold exactly 1 entry
    And the one wait of "assembler" is for the agent and not for any Story, due at "2026-11-17T09:05:54Z"
    When the clock reaches "2026-11-17T09:05:54Z"
    Then the gate queue holds 1 wake for the agent "assembler"
    And the site's wait timers hold exactly 0 entries

  Scenario: A rating change on a published Story moves the same wait
    Given the site "sample" with its wake gate
    And the engine's assembler agent listens through the gate
    And the owner has set the quiet window to 30 minutes after an agent and 5 minutes after a person
    When a person publishes 3 Stories, 6 seconds apart from "2026-11-17T09:00:00Z"
    And a person rates the published Story "story-1" 5 stars at "2026-11-17T09:20:00Z"
    Then the site's wait timers hold exactly 1 entry
    And the one wait of "assembler" is for the agent and not for any Story, due at "2026-11-17T09:25:00Z"

  Scenario: A Story that is still a draft wakes nothing
    Given the site "sample" with its wake gate
    And the engine's assembler agent listens through the gate
    When a person moves the Story "story-1" from idea to draft at "2026-11-17T09:00:00Z"
    Then the gate queue holds 0 wakes for the agent "assembler"
    And the site's wait timers hold exactly 0 entries

  # --- a wake fills the coming issue's slots ----------------------------------------------------------------------------------------------------

  Scenario: A wake fills the coming issue with the Stories that qualified, best rated first
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                            |
      | slow-water  | 3     | Slow water  | Rivers move slower than rain.  |
      | tide-tables | 5     | Tide tables | The new tables are out.        |
    When the assembler wakes
    Then the coming issue is "roundup:weekly:2026-W48"
    And the coming issue holds the slots "tide-tables, slow-water" in that order
    And the coming issue is ready at version 1 for the list "weekly"
    And each slot is one block that links its Story's own page and is the machine's, unpinned
    And the run says it added 2 Stories to the issue of "weekly"

  Scenario: A Story with a cover is added with its cover, and an editor's rewrite keeps the cover
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     | picture                                                                    |
      | tide-tables | 5     | Tide tables | The new tables are out. | https://machines.example/assets/responsive/assets/a/cover-1366.png         |
      | slow-water  | 4     | Slow water  | Rivers move slowly.     |                                                                            |
    When the assembler wakes
    Then the coming issue holds the slots "tide-tables, slow-water" in that order
    And the run says it added 2 Stories to the issue of "weekly"
    And the slot of "tide-tables" ends with its cover "https://machines.example/assets/responsive/assets/a/cover-1366.png"
    When the editor "ada" rewrites the slot of "tide-tables" keeping its cover, as "Better words."
    Then the slot of "tide-tables" is the editor's, pinned, and still reads "Better words."

  Scenario: A Story rated up and given a new headline after it entered the issue shows its cover and the new headline
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     | picture                                                            |
      | tide-tables | 3     | Tide tables | The new tables are out. | https://machines.example/assets/responsive/assets/a/cover-1366.png |
      | slow-water  | 3     | Slow water  | Rivers move slowly.     |                                                                    |
    And the assembler wakes
    When these Stories have qualified
      | story       | stars | title                 | dek                      | picture                                                            |
      | tide-tables | 4     | The tables were wrong | A person mixed them up.  | https://machines.example/assets/responsive/assets/a/cover-1366.png |
      | slow-water  | 3     | Slow water            | Rivers move slowly.      |                                                                    |
    And the assembler wakes
    Then the run says it updated "tide-tables" in the issue of "weekly"
    And the slot of "tide-tables" reads "The tables were wrong" and no longer reads "The new tables are out."
    And the slot of "tide-tables" ends with its cover "https://machines.example/assets/responsive/assets/a/cover-1366.png"
    And the coming issue holds the slots "tide-tables, slow-water" in that order
    And the coming issue is at version 2
    When the assembler wakes
    Then the coming issue is at version 2

  Scenario: A better rated Story that qualifies later stands above the one already in the issue
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | slow-water  | 3     | Slow water  | Rivers move slowly.     |
    And the assembler wakes
    When these Stories have qualified
      | story       | stars | title       | dek                     |
      | slow-water  | 3     | Slow water  | Rivers move slowly.     |
      | tide-tables | 5     | Tide tables | The new tables are out. |
    And the assembler wakes
    Then the coming issue holds the slots "tide-tables, slow-water" in that order
    When the assembler wakes
    Then the coming issue is at version 2

  Scenario: A cover that cannot be read on a later wake stays in the issue
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     | picture                                                            |
      | tide-tables | 5     | Tide tables | The new tables are out. | https://machines.example/assets/responsive/assets/a/cover-1366.png |
    And the assembler wakes
    When these Stories have qualified
      | story       | stars | title       | dek                     | picture |
      | tide-tables | 5     | Tide tables | The new tables are out. |         |
    And the assembler wakes
    Then the slot of "tide-tables" ends with its cover "https://machines.example/assets/responsive/assets/a/cover-1366.png"
    And the coming issue is at version 1

  Scenario: The issue is made once, under the key the list's own tick uses
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    And the assembler wakes
    Then there is 1 Announcement with the once-only key "roundup:weekly:2026-W48"
    And the coming issue is at version 1
    And the second run says nothing was new

  Scenario: A later wake adds only the new Story and leaves an editor's pinned slot alone
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    And the assembler wakes
    And the editor "ada" rewrites the assembled slot of "tide-tables" as "Ada's own words about the tables."
    When these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
      | old-maps    | 4     | Old maps    | A map nobody had seen.  |
    And the assembler wakes
    Then the coming issue holds the slots "tide-tables, old-maps" in that order
    And the slot of "tide-tables" is the editor's, pinned, and still reads "Ada's own words about the tables."
    And the run says it left out "tide-tables", saying "already in the issue"

  Scenario: A Story an editor removed is not added back by a later wake
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
      | old-maps    | 4     | Old maps    | A map nobody had seen.  |
    And the assembler wakes
    And the editor "ada" drops "old-maps" from the coming issue saying "Not this week"
    When the assembler wakes
    Then the coming issue holds the slots "tide-tables" in that order
    And the run says it left out "old-maps", saying "a person removed it from this issue"

  Scenario: A Story that qualified before the list's last sent issue is not in the next one
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    And the assembler wakes
    And the issue went out at "2026-11-23T09:00:00Z"
    And the clock reads "2026-11-24T09:00:00Z"
    When the assembler wakes
    Then the run asked for the Stories that qualified after "2026-11-23T09:00:00Z"
    And there is no Announcement with the once-only key "roundup:weekly:2026-W49"

  Scenario: A list that never sent an issue starts at its own cadence period, not at the whole archive
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    Then the run asked for the Stories that qualified after "2026-11-10T09:00:00Z"

  # --- nothing to do, below the rung, a Story issue, a pause ----------------------------------------------------------------------------------------

  Scenario: When no Story qualified no issue is made, and the run says why
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T09:00:00Z"
    When the assembler wakes
    Then there is no Announcement with the once-only key "roundup:weekly:2026-W48"
    And the run ends nothing for the reason "no_items_reached_bar"

  Scenario: At the rung draft it writes the draft issue, which only a person can release
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "draft"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    Then there is 1 Announcement with the once-only key "roundup:weekly:2026-W48"
    And the coming issue holds the slots "tide-tables" in that order
    And the coming issue needs "hard" approval

  Scenario: Below the rung draft it writes nothing and says what it would add
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "observe"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    Then there is no Announcement with the once-only key "roundup:weekly:2026-W48"
    And the run says it would add "tide-tables" to the issue of "weekly" and wrote nothing

  Scenario: A paused assembler fills nothing
    Given a weekly list that sends on Monday at 04:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the site's agent policy pauses "newsletter" because "Checking the first issues"
    And the clock reads "2026-11-17T09:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    Then the runner starts no run, because the agent is paused
    And there is no Announcement with the once-only key "roundup:weekly:2026-W48"
