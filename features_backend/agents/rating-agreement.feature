Feature: The rating agent is measured against the people who rate
  The rating agent suggests stars beside a Story's rating and a person rates. For every Story it suggested for that a person then rated, the
  rating either kept the suggestion, raised it, lowered it, or (for a five-star candidate, which is never a rating until a person gives five) made
  it a five. Kept, and a candidate made a five, count as agreement; raised and lowered are changes, reported by direction, by Story type and by section (each type has its own quality decision). Agreement
  comes with its 95% interval, and a few decisions are reported as too little evidence rather than as a figure to trust. A suggestion nobody has
  rated yet is pending, not a decision. The report reads indexes only: the agent's reviews by their state index and each Story by its lineage.

  Background:
    Given a site where "rate" was set to "propose" with the command

  Scenario: Suggestions people kept count as agreement
    Given 4 Stories in "news" suggested 4 stars that people rated 4 stars
    And 1 Story in "news" suggested 3 stars that people rated 3 stars
    When an admin asks for the evidence on "rate"
    Then the rating report shows 5 kept, 0 raised, 0 lowered and 0 made five
    And the rating agreement is 5 of 5

  Scenario: Changes are broken down by direction
    Given 3 Stories in "news" suggested 3 stars that people rated 4 stars
    And 2 Stories in "news" suggested 4 stars that people rated 2 stars
    And 1 Story in "news" suggested 4 stars that people rated 4 stars
    When an admin asks for the evidence on "rate"
    Then the rating report shows 1 kept, 3 raised, 2 lowered and 0 made five
    And the rating agreement is 1 of 6

  Scenario: A five-star candidate a person made a five is agreement, one rated lower is a change
    Given 2 Stories in "news" suggested 5 stars that people rated 5 stars
    And 1 Story in "news" suggested 5 stars that people rated 4 stars
    When an admin asks for the evidence on "rate"
    Then the rating report shows 0 kept, 0 raised, 1 lowered and 2 made five
    And the rating agreement is 2 of 3

  Scenario: Agreement is reported by section, each with its own interval
    Given 30 Stories in "news" suggested 4 stars that people rated 4 stars
    And 5 Stories in "opinion" suggested 4 stars that people rated 3 stars
    And 1 Story in "opinion" suggested 4 stars that people rated 4 stars
    When an admin asks for the evidence on "rate"
    Then in the section "news" the rating agreement is 30 of 30
    And in the section "opinion" the rating agreement is 1 of 6
    And in the section "opinion" the upper bound is under the target of 90%
    And the evidence counts 31 accepted, 5 changed and 0 rejected

  Scenario: A few decisions are reported as little evidence
    Given 3 Stories in "news" suggested 4 stars that people rated 4 stars
    When an admin asks for the evidence on "rate"
    Then the rating agreement is 3 of 3
    And the evidence says there is too little evidence

  Scenario: Plenty of agreement reports the agent as ready to promote
    Given 40 Stories in "news" suggested 3 stars that people rated 3 stars
    When an admin asks for the evidence on "rate"
    Then the evidence says the agent is ready to promote

  Scenario: A suggestion nobody has rated is pending, not a decision
    Given 2 Stories in "news" suggested 4 stars that nobody has rated
    And 1 Story in "news" suggested 4 stars that people rated 4 stars
    When an admin asks for the evidence on "rate"
    Then the rating agreement is 1 of 1
    And 2 suggestions are pending

  Scenario: A Story whose record has gone is counted as gone
    Given 1 Story in "news" suggested 4 stars that people rated 4 stars
    And a review of the agent links a Story that has no record
    When an admin asks for the evidence on "rate"
    Then the rating agreement is 1 of 1
    And 1 linked Story is reported as gone

  Scenario: A suggestion another agent made is not the rating agent's
    Given 3 Stories in "news" suggested 4 stars by another agent that people rated 2 stars
    When an admin asks for the evidence on "rate"
    Then the evidence says there are no decisions yet

  Scenario: Only suggestions made since the current rung began are measured
    Given 6 Stories in "news" suggested 4 stars that people rated 2 stars, suggested before the rung began
    And 2 Stories in "news" suggested 4 stars that people rated 4 stars
    When an admin asks for the evidence on "rate"
    Then the rating agreement is 2 of 2

  Scenario: The report reads indexes only
    Given 5 Stories in "news" suggested 4 stars that people rated 4 stars
    When an admin asks for the evidence on "rate"
    Then every read was a read of an index

  Scenario: Agreement is reported by Story type, each with its own interval
    Given 8 "release" Stories in "news" suggested 3 stars that people rated 3 stars
    And 2 "release" Stories in "news" suggested 3 stars that people rated 4 stars
    And 3 "article" Stories in "news" suggested 4 stars that people rated 4 stars
    When an admin asks for the evidence on "rate"
    Then for the Story type "release" the rating agreement is 8 of 10
    And for the Story type "article" the rating agreement is 3 of 3
