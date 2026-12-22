Feature: Walkthrough: a message for every new item, sent when the item goes live
  A reader who wants everything takes the every-item list. A Story going live with three stars or more, or reaching them later, is one message, at once, with nobody asked: the list works at
  the rung publish_auto and the site's policy approves each message as it is made. The records are the newsletter's: one Announcement for the Story and one email Delivery. Nothing here
  reaches a real reader.

  Background:
    Given the newsroom "machines" at "2026-11-16T15:00:00Z", whose lists work at the rung "publish_auto"
      | list    | name       | cadence | sent | working document |
      | stories | Everything | each    |      | delivery         |
      | second  | Second     | each    |      | delivery         |
    And the readers "ann, bo" confirmed the list "stories"
    And the readers "ann" confirmed the list "second"

  Scenario: Nobody acts, and each Story reaches each reader once, even a reader of two lists
    When the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    Then the readers "ann, bo" were each mailed "Agents that lie" and nothing else
    And Today for "2026-11-17" says "✓ Sent · second, stories · 1 item · 2 sent · no cost recorded"

  Scenario: A Story under three stars is mailed to nobody, and Today says why
    When the Story "a-dull-day" goes live with 2 stars at "2026-11-17T15:00:00Z"
    Then nobody was mailed
    And Today for "2026-11-17" says "1 no_list_carries_story"
    And Today for "2026-11-17" shows no send

  Scenario: The same wakes delivered twice, or a Story published again, send nothing twice
    Given the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    When every wake so far is delivered again
    Then the readers "ann, bo" were each mailed "Agents that lie" and nothing else

  Scenario: A reader who complained is never mailed again
    Given the reader "bo" complained about an earlier message
    When the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    Then the readers "ann" were each mailed "Agents that lie" and nothing else
    And Today for "2026-11-17" says "· 1 item · 1 sent ·"

  Scenario: An error in a message is corrected with a second one
    Given the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"
    When "ellie" corrects the email of "story-published:agents-that-lie", saying the Story's title is "Agents that sometimes lie"
    And the clock moves on to "2026-11-17T15:10:00Z"
    Then the first email is superseded by the correction, and stays sent to its readers
    And the readers "ann, bo" were each mailed "Agents that lie; Correction: Agents that sometimes lie" and nothing else
