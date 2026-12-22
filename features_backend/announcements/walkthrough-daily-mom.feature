Feature: Walkthrough: the daily Machines on Machines summary, a day at a time
  The daily summary is the weekly newsletter with another cadence in its settings: every day at 07:00 New York time, 12:00 UTC in winter. The working document is the Delivery's own words,
  so a day leaves no Story and no archive page. At the rung publish_soft a day's summary goes at its time unless a person stopped it; at the rung prepare, where Machines on Machines
  keeps it today, it waits for a person. A day with nothing sends nothing and says so. Nothing here reaches a real reader.

  Background:
    Given the newsroom "machines" at "2026-11-15T15:00:00Z", whose lists work at the rung "publish_soft"
      | list  | name      | cadence | sent  | working document |
      | daily | The daily | daily   | 07:00 | delivery         |
    And the readers "ann, bo" confirmed the list "daily"

  Scenario: Nobody acts, and the day's summary goes at its time
    When the Story "agents-that-lie" goes live with 3 stars at "2026-11-17T15:00:00Z"
    And the Story "tide-tables" goes live with 5 stars at "2026-11-17T20:00:00Z"
    Then the issue "roundup:daily:2026-11-18" holds "agents-that-lie, tide-tables"
    And the issue "roundup:daily:2026-11-18" has no Story on the board
    When the clock moves on to "2026-11-18T12:05:00Z"
    Then the issue "roundup:daily:2026-11-18" was approved by "system" at its lock time
    And the readers "ann, bo" were each mailed "The daily from Machines News, November 18" and nothing else
    And Today for "2026-11-18" says "✓ Sent · daily · 2 items · 2 sent · no cost recorded"

  Scenario: A day with nothing sends nothing and says so
    When the clock moves on to "2026-11-17T12:05:00Z"
    Then nobody was mailed
    And there is no issue "roundup:daily:2026-11-17"
    And Today for "2026-11-17" says "Nothing to do: 1 no_items_reached_bar"
    And Today for "2026-11-17" shows no send

  Scenario: A person stops a day's summary, and its Stories are in the next day's
    Given the Story "agents-that-lie" goes live with 3 stars at "2026-11-17T15:00:00Z"
    When "ellie" stops the issue "roundup:daily:2026-11-18"
    And the clock moves on to "2026-11-18T12:05:00Z"
    Then nobody was mailed
    When the Story "tide-tables" goes live with 5 stars at "2026-11-18T20:00:00Z"
    Then the issue "roundup:daily:2026-11-19" holds "agents-that-lie, tide-tables"
    When the clock moves on to "2026-11-19T12:05:00Z"
    Then the readers "ann, bo" were each mailed "The daily from Machines News, November 19" and nothing else

  Scenario: Two days running, no Story is in both
    Given the Story "agents-that-lie" goes live with 3 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-18T12:05:00Z"
    When the Story "tide-tables" goes live with 5 stars at "2026-11-18T20:00:00Z"
    Then the issue "roundup:daily:2026-11-19" holds "tide-tables"
    When the clock moves on to "2026-11-19T12:05:00Z"
    Then the readers "ann, bo" were each mailed "The daily from Machines News, November 18; The daily from Machines News, November 19" and nothing else

  Scenario: A quiet day after a day with news sends nothing, not yesterday's Stories again
    Given the Story "agents-that-lie" goes live with 3 stars at "2026-11-17T15:00:00Z"
    When the clock moves on to "2026-11-20T15:00:00Z"
    Then the readers "ann, bo" were each mailed "The daily from Machines News, November 18" and nothing else
    And Today for "2026-11-19" says "Nothing to do: 1 no_items_reached_bar"

  Scenario: The same wakes delivered twice send nothing twice
    Given the Story "agents-that-lie" goes live with 3 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-18T12:05:00Z"
    When every wake so far is delivered again
    Then the readers "ann, bo" were each mailed "The daily from Machines News, November 18" and nothing else

  Scenario: At the rung prepare nobody acting sends nothing, and an unreleased day is cancelled when the next one's time comes
    Given the newsroom "machines" at "2026-11-15T15:00:00Z", whose lists work at the rung "prepare"
      | list  | name      | cadence | sent  | working document |
      | daily | The daily | daily   | 07:00 | delivery         |
    And the readers "ann, bo" confirmed the list "daily"
    When the Story "agents-that-lie" goes live with 3 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-18T15:00:00Z"
    Then nobody was mailed
    And Today for "2026-11-18" has the issue "roundup:daily:2026-11-18" Overdue, waiting for a person's approval, with one flag
    When the clock moves on to "2026-11-19T12:05:00Z"
    Then the issue "roundup:daily:2026-11-18" is cancelled because "not released before the next period; items carried forward"
    And the issue "roundup:daily:2026-11-20" holds "agents-that-lie"
    And nobody was mailed

  Scenario: An error in a day's summary is corrected with a second message
    Given the Story "agents-that-lie" goes live with 3 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-18T12:05:00Z"
    When "ellie" corrects the email of "roundup:daily:2026-11-18", saying "A correction: the study had 40 agents, not 400."
    Then the first email is superseded by the correction, and stays sent to its readers
    When "ellie" approves the issue "roundup:daily:2026-11-18"
    Then the last email says "the study had 40 agents, not 400"
