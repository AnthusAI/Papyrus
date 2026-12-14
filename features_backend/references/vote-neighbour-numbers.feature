Feature: A person's accept or reject records the neighbourhood it was cast in, once, so relevance can be backtested later without leakage
  The read-only backtest on Machines on Machines could not say whether a neighbour score predicts an editor's accept or reject beyond the Cyclotron's
  confidence: every person rejection fell in the first week and the features were not kept. So the vote itself now records them, as they were when it was cast: the
  highest similarity to an accepted and to a rejected Reference, the similarity-weighted accepted share of the ten nearest decided ones, and the Cyclotron's
  confidence. They are computed once, at the vote, from the site's vectors; a lookup that cannot answer records that it was not available and why, and never blocks
  the vote. A Reference keeps only its latest vote, so a later vote that is not a person's accept or reject carries none. (The site function that records the vote is
  tested in scripts/test-vote-neighbours.ts; the numbers are tested here.) Everything is synthetic: a small in-memory vector index.

  Scenario: The numbers describe the neighbourhood at the vote, and the Reference is never its own neighbour
    Given an index holding 12 accepted References and 3 rejected ones around a Reference being voted on
    When a person votes and the neighbourhood is recorded
    Then the vote's nearest accepted similarity is high and its nearest rejected similarity is low
    And the vote's accepted share among the 10 nearest decided References is 100%
    And the Reference being voted on is not among the neighbours counted

  Scenario: Too few decided neighbours give the maxima but no share
    Given an index holding 1 accepted References and 0 rejected ones around a Reference being voted on
    When a person votes and the neighbourhood is recorded
    Then the vote's nearest accepted similarity is high and its nearest rejected similarity is none
    And the vote's accepted share is none because only 1 decided neighbours exist

  Scenario: A Reference with no vector records that the numbers were not available, and why
    Given an index with no vector for the Reference being voted on
    When a person votes and the neighbourhood is recorded
    Then the vote records the neighbourhood as not available because "this Reference has no summary vector in the site's index"

  Scenario: The latest vote keeps its neighbourhood and a vote with none clears the last one's
    Given a person's vote that recorded its neighbourhood
    Then reading the Reference's latest vote shows the neighbourhood
    When a machine's vote is written over it
    Then the Reference's vote fields clear the neighbourhood
