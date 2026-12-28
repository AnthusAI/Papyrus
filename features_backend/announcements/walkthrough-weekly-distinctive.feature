Feature: Walkthrough: the weekly Distinctive Mark email, from the first Story of the week to the line on Today
  Distinctive Mark mails its readers once a week. The issue is a Story that stands on the board all week: the assembler adds each Story that reaches three stars, editors steer it, an
  admin approves it, and it goes at the list's time with nobody present. Then the issue is a page on the site and Today has one line for the send. The list here sends on Monday at 07:00
  New York time, 12:00 UTC in winter. Every run below is the one the site makes: a Story going live wakes the assembler, the list's schedule wakes it again, and the Delivery's own timer
  sends it. Readers, consent and suppression are Caducus's own; only the mail provider and the public page are stand-ins. Nothing here reaches a real reader.

  Background:
    Given the newsroom "distinctive" at "2026-11-15T15:00:00Z", whose lists work at the rung "prepare"
      | list   | name              | cadence | sent         | working document |
      | weekly | The weekly letter | weekly  | monday 07:00 | story            |
    And the readers "ann, bo, cy" confirmed the list "weekly"
    And the reader "cy" complained about an earlier message

  Scenario: The week's issue fills, is steered, approved and sent once
    When the Story "silver-marks" goes live with 4 stars at "2026-11-17T15:00:00Z"
    Then the issue "roundup:weekly:2026-W48" is a draft Story on the board
    When the Story "quiet-news" goes live with 2 stars at "2026-11-18T15:00:00Z"
    And the Story "red-seal" goes live with 5 stars at "2026-11-19T15:00:00Z"
    And the Story "paper-moon" goes live with 3 stars at "2026-11-20T15:00:00Z"
    And the editor "ellie" writes the entry of "silver-marks" in "roundup:weekly:2026-W48" as "Ellie on silver"
    And the editor "ellie" takes "paper-moon" out of "roundup:weekly:2026-W48" because "we ran one like it"
    And the Story "last-call" goes live with 4 stars at "2026-11-21T15:00:00Z"
    Then the issue "roundup:weekly:2026-W48" holds "red-seal, silver-marks, last-call"
    When "ryan" approves the issue "roundup:weekly:2026-W48"
    Then nobody was mailed
    When the clock moves on to "2026-11-23T12:05:00Z"
    Then the issue "roundup:weekly:2026-W48" was approved by "ryan" at its lock time
    And the readers "ann, bo" were each mailed "The weekly letter from Distinctive News, November 23" and nothing else
    And the last email says "3 stories from the past week."
    And the last email says "Ellie on silver"
    And the last email does not say "Paper moon"
    And the page of the issue "roundup:weekly:2026-W48" is published once, on the approval of "ryan"
    And Today for "2026-11-23" says "✓ Sent · weekly · 3 items · 2 sent · no cost recorded"

  Scenario: Nobody acts, so nothing goes, and the Stories are in the next issue
    When the Story "silver-marks" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-24T15:00:00Z"
    Then nobody was mailed
    And Today for "2026-11-24" has the issue "roundup:weekly:2026-W48" Overdue, waiting for a person's approval, with one flag
    When the Story "red-seal" goes live with 5 stars at "2026-11-25T15:00:00Z"
    Then the issue "roundup:weekly:2026-W49" holds "red-seal, silver-marks"
    When the clock moves on to "2026-11-30T12:05:00Z"
    Then the issue "roundup:weekly:2026-W48" is cancelled because "not released before the next period; items carried forward"
    And nobody was mailed

  Scenario: An issue approved late still goes, and the next one does not repeat it
    Given the Story "silver-marks" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And the clock moves on to "2026-11-23T14:00:00Z"
    When "ryan" approves the issue "roundup:weekly:2026-W48"
    Then the readers "ann, bo" were each mailed "The weekly letter from Distinctive News, November 23" and nothing else
    When the Story "red-seal" goes live with 5 stars at "2026-11-25T15:00:00Z"
    Then the issue "roundup:weekly:2026-W49" holds "red-seal"

  Scenario: The same wakes delivered twice send nothing twice
    Given the Story "silver-marks" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And "ryan" approves the issue "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T12:05:00Z"
    When every wake so far is delivered again
    Then the readers "ann, bo" were each mailed "The weekly letter from Distinctive News, November 23" and nothing else
    And the page of the issue "roundup:weekly:2026-W48" is published once, on the approval of "ryan"

  Scenario: An error in a sent issue is corrected with a second message, because an email cannot be recalled
    Given the Story "silver-marks" goes live with 4 stars at "2026-11-17T15:00:00Z"
    And "ryan" approves the issue "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T12:05:00Z"
    When "ellie" corrects the email of "roundup:weekly:2026-W48", saying "A correction: the silver was marked in 1720, not 1702."
    And the clock moves on to "2026-11-23T13:00:00Z"
    Then the first email is superseded by the correction, and stays sent to its readers
    And the readers "ann, bo" were each mailed "The weekly letter from Distinctive News, November 23" and nothing else
    When "ryan" approves the issue "roundup:weekly:2026-W48"
    Then the last email says "the silver was marked in 1720, not 1702"
