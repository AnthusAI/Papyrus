Feature: Whenever the announce agent wakes for an Announcement, a correction a crash left half done is finished and what cannot be finished is on Today
  A correction is three ordered writes with nothing to hold them together (the successor Delivery, the old Delivery marked superseded, the "supersedes"
  relation), so a crash can stop after any of them. The announce agent's wake for an Announcement reads that Announcement's Deliveries, one index read, and puts
  right what it can before anything is sent: a successor whose predecessor is not marked superseded is finished, a superseded Delivery still in the due index
  leaves it, and a missing "supersedes" relation is written. No second post is made, because the old Delivery is superseded before any attempt could open on it.
  What a wake cannot finish is never guessed: two generations of one channel and account that are both live with no correction between them, and a Delivery whose
  words file is missing or does not match its hash, are each one flag, found again by its id, which Today lists under Needs attention with the Delivery ids in its
  words. The attempt guard stays as it was: an attempt never opens on a lower generation or on words that do not match.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-11-17T09:00:00Z"
    And the Story "slow-water" is at version 3
    And the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:00:00Z" and these Deliveries
      | channel | account  | approval | text        |
      | x       | handle-1 | none     | First words |
    And one worker serves the channel "x" account "handle-1"

  Scenario: A crash after the successor is created is finished on the next wake, and the old words are never sent again
    Given the Delivery "x" "handle-1" has been sent
    And the next update of a Delivery fails as if the connection dropped
    When the person "ellie" corrects the Delivery "x" "handle-1" with the words "Corrected words"
    Then the call fails
    And the Delivery "x" "handle-1" generation 1 is "sent"
    When a wake checks the Announcement of the Delivery "x" "handle-1"
    Then the check finished the correction of generation 1 by generation 2 of "x" "handle-1"
    And the Delivery "x" "handle-1" generation 1 is superseded by generation 2
    And generation 2 of "x" "handle-1" is linked to generation 1 by a supersedes relation
    And the live Delivery of "x" "handle-1" is generation 2
    And the catalog holds 2 Deliveries
    When the worker sends generation 1 of "x" "handle-1"
    Then the call is refused saying "superseded"
    And nothing was sent

  Scenario: The old Delivery of a finished correction leaves the due index
    Given the Delivery "x" "handle-1" has been sent
    And the person "ellie" corrects the Delivery "x" "handle-1" with the words "Corrected words"
    And the superseded generation 1 of "x" "handle-1" is back in the due index
    When a wake checks the Announcement of the Delivery "x" "handle-1"
    Then the check took generation 1 of "x" "handle-1" out of the due index
    And the Delivery "x" "handle-1" generation 1 is not in the due index
    And the Delivery "x" "handle-1" generation 1 has no due time

  Scenario: A crash after the old Delivery was marked, before the relation was written, has the relation written on the next wake
    Given the Delivery "x" "handle-1" has been sent
    And the next write of a relation fails as if the connection dropped
    When the person "ellie" corrects the Delivery "x" "handle-1" with the words "Corrected words"
    Then the call fails
    And the Delivery "x" "handle-1" generation 1 is superseded by generation 2
    When a wake checks the Announcement of the Delivery "x" "handle-1"
    Then the check wrote the supersedes relation of generation 2 of "x" "handle-1"
    And generation 2 of "x" "handle-1" is linked to generation 1 by a supersedes relation

  Scenario: A second wake finds nothing left to do
    Given the Delivery "x" "handle-1" has been sent
    And the next update of a Delivery fails as if the connection dropped
    And the person "ellie" corrects the Delivery "x" "handle-1" with the words "Corrected words"
    And a wake checks the Announcement of the Delivery "x" "handle-1"
    When a wake checks the Announcement of the Delivery "x" "handle-1" again
    Then the check changed nothing
    And the catalog holds 2 Deliveries

  Scenario: An Announcement with nothing wrong is left exactly as it was
    When a wake checks the Announcement of the Delivery "x" "handle-1"
    Then the check changed nothing
    And no flag was raised

  Scenario: Two live generations with no correction between them are never guessed at, and the lower one is never sent
    Given the Delivery "x" "handle-1" has been sent
    And generation 2 of "x" "handle-1" is written with the words "Second words" and no link to the generation below it
    When a wake checks the Announcement of the Delivery "x" "handle-1"
    Then exactly 1 flag names generation 1 and generation 2 of "x" "handle-1"
    And Needs attention on Today lists 1 flag naming generation 1 and generation 2 of "x" "handle-1"
    And the Delivery "x" "handle-1" generation 1 is "sent"
    When a wake checks the Announcement of the Delivery "x" "handle-1" again
    Then exactly 1 flag names generation 1 and generation 2 of "x" "handle-1"
    When the worker sends generation 1 of "x" "handle-1"
    Then the call is refused saying "a newer generation exists"
    And nothing was sent
    And generation 1 of "x" "handle-1" has no attempts

  Scenario: A Delivery whose words file is missing is not sent and is flagged once
    Given the words file of the Delivery "x" "handle-1" is lost
    When a wake checks the Announcement of the Delivery "x" "handle-1"
    Then exactly 1 flag says the words of the Delivery "x" "handle-1" cannot go out because "its words file is missing"
    And nothing was sent
    And the Delivery "x" "handle-1" has no attempts
    When a wake checks the Announcement of the Delivery "x" "handle-1" again
    Then exactly 1 flag says the words of the Delivery "x" "handle-1" cannot go out because "its words file is missing"

  Scenario: A Delivery whose words file does not match its hash is flagged
    Given the words file of the Delivery "x" "handle-1" is replaced by "Words nobody checked"
    When a wake checks the Announcement of the Delivery "x" "handle-1"
    Then exactly 1 flag says the words of the Delivery "x" "handle-1" cannot go out because "does not match the row's content hash"

  Scenario: A Delivery that already went is not checked for its words
    Given the Delivery "x" "handle-1" has been sent
    And the words file of the Delivery "x" "handle-1" is lost
    When a wake checks the Announcement of the Delivery "x" "handle-1"
    Then the check changed nothing
