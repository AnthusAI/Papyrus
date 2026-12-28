Feature: Walkthrough: the weekly Machines on Machines newsletter, which only goes when a person approves it
  The same records and the same runs as the weekly Distinctive Mark email. Two things in the list's settings differ: it goes on Monday at 04:00 New York time, 09:00 UTC in winter, and
  its words are the Delivery's own, so there is no issue Story and no archive page. Review is hard: silence sends nothing. The list has no rule about sources, because a published Story
  has already passed the checklist that asks for them. Nothing here reaches a real reader.

  Background:
    Given the newsroom "machines" at "2026-11-15T15:00:00Z", whose lists work at the rung "prepare"
      | list   | name       | cadence | sent         | working document |
      | weekly | The weekly | weekly  | monday 04:00 | delivery         |
    And the readers "ann, bo" confirmed the list "weekly"

  Scenario: The week's issue fills, a person approves it, and it goes at 04:00 on Monday
    When the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And the Story "a-dull-day" goes live with 2 stars at "2026-11-18T15:00:00Z"
    And the Story "tide-tables" goes live with 5 stars at "2026-11-19T15:00:00Z"
    Then the issue "roundup:weekly:2026-W48" holds "tide-tables, agents-that-lie"
    And the issue "roundup:weekly:2026-W48" has no Story on the board
    When "ryan" approves the issue "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T08:59:00Z"
    Then nobody was mailed
    When the clock moves on to "2026-11-23T09:05:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And Today for "2026-11-23" says "✓ Sent · weekly · 2 items · 2 sent · no cost recorded"

  Scenario: Nobody acts, so nothing goes, and the Stories are in the next issue
    When the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-23T15:00:00Z"
    Then nobody was mailed
    And Today for "2026-11-23" has the issue "roundup:weekly:2026-W48" Overdue, waiting for a person's approval, with one flag
    And the issue "roundup:weekly:2026-W49" holds "agents-that-lie"
    When the clock moves on to "2026-11-30T09:05:00Z"
    Then the issue "roundup:weekly:2026-W48" is cancelled because "not released before the next period; items carried forward"
    And nobody was mailed

  Scenario: An issue approved late still goes, and the next one does not repeat it
    Given the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-23T15:00:00Z"
    And the issue "roundup:weekly:2026-W49" holds "agents-that-lie"
    When "ryan" approves the issue "roundup:weekly:2026-W48"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    When the Story "tide-tables" goes live with 5 stars at "2026-11-25T15:00:00Z"
    Then the issue "roundup:weekly:2026-W49" holds "tide-tables"

  Scenario: The same wakes delivered twice send nothing twice
    Given the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And "ryan" approves the issue "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T09:05:00Z"
    When every wake so far is delivered again
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else

  Scenario: An error in a sent issue is corrected with a second message
    Given the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And "ryan" approves the issue "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T09:05:00Z"
    When "ellie" corrects the email of "roundup:weekly:2026-W48", saying "A correction: the study had 40 agents, not 400."
    Then the first email is superseded by the correction, and stays sent to its readers
    When "ryan" approves the issue "roundup:weekly:2026-W48"
    Then the last email says "the study had 40 agents, not 400"

  Scenario: An issue nobody acted on that now sits behind a sent issue is cancelled, so it cannot be approved and resend its Stories
    When the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-23T15:00:00Z"
    And "ryan" approves the issue "roundup:weekly:2026-W49"
    And the clock moves on to "2026-11-30T09:05:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 30" and nothing else
    When the Story "red-seal" goes live with 5 stars at "2026-11-30T13:00:00Z"
    Then the issue "roundup:weekly:2026-W48" is cancelled because "not released before the next period; items carried forward"
