Feature: Reader proposal holds, vote exclusions, alerts and the feedback export run on the caller's own sign-in
  Unpinning, holding and releasing a proposal, listing vote alerts and exporting reader feedback run their existing functions on the caller's token with no AWS credentials,
  for an editor. Leaving votes out of a proposal's count, and restoring them, change a public tally and are for the admin group.

  Scenario: An editor holds a proposal on their own sign-in
    Given an A12 site whose acting group is "editor" holds one proposal and two reader comments
    When the A12 person runs "readers hold-proposal" on the proposal "proposal-1"
    Then the A12 answer exits with code 0 and names the proposal "proposal-1"
    And the A12 site received a proposal edit with the action "hold" and no AWS service was reached

  Scenario: An editor is refused leaving votes out of a count
    Given an A12 site whose acting group is "editor" holds one proposal and two reader comments
    When the A12 person excludes votes with "readers exclude-votes" on the proposal "proposal-1" under the rule "new-accounts-24h"
    Then the A12 call is refused with a message that names the admin group
    And the A12 site received nothing

  Scenario: An admin leaves votes out of a count and the exclusion id comes back
    Given an A12 site whose acting group is "admin" holds one proposal and two reader comments
    When the A12 person excludes votes with "readers exclude-votes" on the proposal "proposal-1" under the rule "new-accounts-24h"
    Then the A12 answer exits with code 0 and names the proposal "exclusion-1"

  Scenario: An editor exports the reader feedback since a time
    Given an A12 site whose acting group is "editor" holds one proposal and two reader comments
    When the A12 person exports the feedback since "2026-12-01T00:00:00Z"
    Then the A12 answer holds a feedback file with exactly the comment "c1"
