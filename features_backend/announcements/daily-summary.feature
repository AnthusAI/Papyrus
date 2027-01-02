Feature: A daily summary list sends one summary a day through the same assembly, lock and send as the weekly issue
  A site may have a list set to the daily cadence (first on Machines on Machines). Nothing about it is in code: it is a list in the site's data with a send time, a time zone, a rule
  and a rung. Each day at that time the summary holds the Stories that qualified since the last summary that went (three stars or better, from reviewed sources where the list says so),
  best rated first, in the Delivery's own words, with no issue Story and no archive page. It is built by the assembler that builds the weekly issue, under the key the list's tick uses,
  and it goes the way every Delivery goes: at the rung publish_soft it goes at its send time unless a person stopped or changed it, and at the rung prepare it goes only when a person
  approved it. A day with nothing sends nothing and says so. Nothing here sends a mail or reaches the network.

  Scenario: A day with Stories makes one summary, best rated first
    Given a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "publish_soft"
    And the clock reads "2026-11-17T21:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                            |
      | slow-water  | 3     | Slow water  | Rivers move slower than rain.  |
      | tide-tables | 5     | Tide tables | The new tables are out.        |
      | old-maps    | 4     | Old maps    | Maps that nobody redrew.       |
    When the assembler wakes
    Then the coming issue is "roundup:daily:2026-11-18"
    And the coming issue holds the slots "tide-tables, old-maps, slow-water" in that order
    And the coming issue is ready at version 1 for the list "daily"
    And the run says it added 3 Stories to the issue of "daily"

  Scenario: The summary is made once, however many times the assembler wakes
    Given a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "publish_soft"
    And the clock reads "2026-11-17T21:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    And the assembler wakes
    Then there is 1 Announcement with the once-only key "roundup:daily:2026-11-18"
    And the coming issue is at version 1
    And the second run says nothing was new

  Scenario: A Story that went out in a summary is not in the next day's
    Given a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "publish_soft"
    And the clock reads "2026-11-17T21:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     | at                   |
      | tide-tables | 4     | Tide tables | The new tables are out. | 2026-11-17T15:00:00Z |
    And the assembler wakes
    And the issue went out at "2026-11-18T12:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     | at                   |
      | tide-tables | 4     | Tide tables | The new tables are out. | 2026-11-17T15:00:00Z |
      | old-maps    | 3     | Old maps    | Maps nobody redrew.     | 2026-11-18T20:00:00Z |
    And the clock reads "2026-11-18T21:00:00Z"
    When the assembler wakes
    Then the run asked for the Stories that qualified after "2026-11-18T12:00:00Z"
    And the coming issue is "roundup:daily:2026-11-19"
    And the coming issue holds the slots "old-maps" in that order

  Scenario: A day with nothing makes no summary and says so
    Given a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "publish_soft"
    And the clock reads "2026-11-17T21:00:00Z"
    When the assembler wakes
    Then there is no Announcement with the once-only key "roundup:daily:2026-11-18"
    And the run ends nothing for the reason "no_items_reached_bar"

  Scenario: At publish_soft the summary goes at its send time when nobody stopped it
    Given a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "publish_soft"
    And the clock reads "2026-11-17T21:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    Then the coming issue is not approved by anybody
    And the coming issue may not go at "2026-11-18T11:59:00Z" because "waiting for its release time"
    And the coming issue may go at "2026-11-18T12:00:00Z"

  Scenario: A person who stops the summary holds it, and its Stories wait for the next day
    Given a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "publish_soft"
    And the clock reads "2026-11-17T21:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    And the assembler wakes
    When the person "ellie" stops the coming issue
    Then the coming issue is withdrawn and will not go
    When the clock reads "2026-11-18T21:00:00Z"
    And the assembler wakes
    Then the coming issue is "roundup:daily:2026-11-19"
    And the coming issue holds the slots "tide-tables" in that order

  Scenario: At prepare the summary goes only when a person approves it
    Given a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "prepare"
    And the clock reads "2026-11-17T21:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    Then the coming issue may not go at "2026-11-18T12:00:00Z" because "waiting for approval"
    When the person "ellie" approves the coming issue as it stands
    Then the coming issue may go at "2026-11-18T12:00:00Z"

  Scenario: A daily list makes no issue Story and no archive page
    Given a daily list that sends at 07:00 New York time with the Delivery as its working document, and the policy sets "newsletter" to "publish_soft"
    And the clock reads "2026-11-17T21:00:00Z"
    And these Stories have qualified
      | story       | stars | title       | dek                     |
      | tide-tables | 4     | Tide tables | The new tables are out. |
    When the assembler wakes
    Then the Delivery's words are the only document of the coming issue
