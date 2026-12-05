Feature: A run's input, output and error are kept in S3, not in the catalog
  A run's row in the catalog holds keys and short summaries. What the run was given and what it made can be whole documents, and text does not
  belong in DynamoDB, so one run has one stored body: a single JSON file of its input, its normalized input, its output and its error. Reading a
  run's body gives back exactly what was stored. A run whose stored body is missing says so plainly, naming the run, and never shows an empty
  body in its place.

  Scenario: A run's body is stored once and read back whole
    Given a store for run bodies
    When the body of run "run-1" is stored with the input "story-1" and the output "a drafted title"
    Then reading the body of run "run-1" gives the input "story-1" and the output "a drafted title"
    And the run has exactly one stored body

  Scenario: Storing the body again replaces it
    Given a store for run bodies
    When the body of run "run-1" is stored with the input "story-1" and the output "a first title"
    And the body of run "run-1" is stored with the input "story-1" and the output "a second title"
    Then reading the body of run "run-1" gives the input "story-1" and the output "a second title"
    And the run has exactly one stored body

  Scenario: A run with no stored body says which run it is
    Given a store for run bodies
    When the body of run "run-9" is read
    Then the read fails saying that run "run-9" has no stored body

  Scenario: A finished run's row holds no output text
    Given a store for run bodies
    When run "run-1" is recorded as finished with the output naming story "story-7" and the title "A drafted title"
    Then the row written for run "run-1" holds no input, output or error
    And the stored output of run "run-1" names story "story-7" and the title "A drafted title"

  Scenario: Finishing a run keeps what the run was given
    Given a store for run bodies
    And the body of run "run-1" is stored with the input "story-1" and the output "nothing yet"
    When run "run-1" is recorded as finished with the output naming story "story-1" and the title "A drafted title"
    Then the stored input of run "run-1" is still "story-1"
    And the stored output of run "run-1" names story "story-1" and the title "A drafted title"

  Scenario: The run view shows the output read from S3
    Given a store for run bodies
    And run "run-1" finished with the output naming story "story-7" and the title "A drafted title"
    When the run view is built for run "run-1"
    Then the run view names story "story-7" and the title "A drafted title"

  Scenario: The run view says plainly that a run's body is missing
    Given a store for run bodies
    And the run "run-9" has a row but no stored body
    When the run view is built for run "run-9"
    Then the run view shows the error "run run-9 has no stored body" and no title

  Scenario: Converting the old runs twice changes nothing the second time
    Given a store for run bodies
    And the run "run-1" is an old one whose row holds the input "story-1" and the output "a drafted title"
    And the run "run-2" is an old one whose row holds no body at all
    When the old runs are converted
    Then 1 run is converted and 1 is given an empty body
    And the row of run "run-1" holds no input, output or error
    And reading the body of run "run-1" gives the input "story-1" and the output "a drafted title"
    When the old runs are converted
    Then no run is converted and the store is as it was
