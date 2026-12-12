@backend @topic-date
Feature: A Reference with no source date is placed by its arrival date
  Ryan decided (2026-12-12, PPY-2bb2a9): in topic analysis a Reference with no source publication date is placed by the date it arrived, and the analysis says so.
  The topic scope index sorts by the Reference's topic date: the source publication date when it begins with an ISO day, otherwise the arrival date (the stored
  feedArrivalAt, else the date the row was created). Every writer of the topic scope key writes the topic date with it. Nothing here touches production.

  Scenario: A source date places the Reference
    Given an accepted Reference published on "2026-03-14"
    Then its topic date is "2026-03-14" and it is placed by its source date

  Scenario: No source date means the arrival date places it
    Given an accepted Reference with no source date that arrived on "2026-04-02T09:15:00.000Z"
    Then its topic date is "2026-04-02T09:15:00.000Z" and it is placed by its arrival date

  Scenario: A source date that is not an ISO day does not place the Reference
    Given an accepted Reference whose source date is "March 14, 2026" that arrived on "2026-04-02T09:15:00.000Z"
    Then its topic date is "2026-04-02T09:15:00.000Z" and it is placed by its arrival date

  Scenario: The stored arrival wins over the creation date
    Given an undated accepted Reference created on "2026-05-01T00:00:00Z" that arrived on "2026-04-02T09:15:00.000Z"
    Then its topic date is "2026-04-02T09:15:00.000Z" and it is placed by its arrival date

  Scenario: A vote sets the topic date with the key
    Given a pending Reference with no source date that arrived on "2026-04-02T09:15:00.000Z"
    When the topic date Reference is accepted
    Then its patch sets the key and the topic date "2026-04-02T09:15:00.000Z"

  Scenario: A vote that takes the Reference out of the scope clears both
    Given an accepted Reference published on "2026-03-14" that holds its key and topic date
    When the topic date Reference is rejected
    Then its patch clears the key and the topic date

  Scenario: A Section change keeps the topic date
    Given an accepted Reference published on "2026-03-14" that holds its key and topic date
    When the topic date Reference moves to the Policy Section
    Then its patch moves the key to Policy and keeps the topic date "2026-03-14"

  Scenario: A new version carries the arrival date it was placed by
    Given an accepted Reference with no source date that arrived on "2026-04-02T09:15:00.000Z" and holds its key and topic date
    When a new version of the topic date Reference is written later
    Then the new version has the same topic date "2026-04-02T09:15:00.000Z"

  Scenario: Creation through the feed keys carries the topic date
    Given a new accepted Reference with no source date that arrived on "2026-04-02T09:15:00.000Z"
    Then its feed keys include the topic scope key and the topic date "2026-04-02T09:15:00.000Z"

  Scenario: The backfill sets the topic date once and counts the arrival-placed References
    Given accepted References written before the topic date existed, two dated and one with no source date
    When the topic date backfill runs twice
    Then the first run sets the key and topic date on all three and counts one placed by arrival
    And the second topic date run writes nothing

  Scenario: The backfill corrects a topic date when the source date is repaired
    Given an accepted Reference placed by its arrival date whose source date is then repaired to "2026-03-14"
    When the topic date backfill runs once
    Then its topic date becomes "2026-03-14"
