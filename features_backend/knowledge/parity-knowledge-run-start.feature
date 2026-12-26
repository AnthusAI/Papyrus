Feature: An admin starts the site's knowledge run on their own sign-in
  Besides its weekly run, a site's knowledge run can be started once by an admin, with no AWS login. The site's runner starts the pipeline of its own site and no other, sets the
  money for the model calls aside, and closes the run with what it really cost.

  Scenario: An admin starts a run and its real cost is counted
    Given a knowledge run start site
    When a knowledge run start admin starts the run
    And the knowledge run start runner takes the wake
    Then the knowledge run start pipeline of the site was started once with only its publication
    And the knowledge run start run is "running" and $0.50 counts against the budget
    When the knowledge run start pipeline ends as "SUCCEEDED" having cost $0.12
    And the knowledge run start timer comes
    Then the knowledge run start run is "completed" and $0.12 counts against the budget

  Scenario: A pipeline that says nothing about its cost is charged what was set aside
    Given a knowledge run start site
    When a knowledge run start admin starts the run
    And the knowledge run start runner takes the wake
    And the knowledge run start pipeline ends as "FAILED" with no cost recorded
    And the knowledge run start timer comes
    Then the knowledge run start run is "failed" and $0.50 counts against the budget

  Scenario: A canceled run has its pipeline stopped and is charged what was set aside when no cost is recorded
    Given a knowledge run start site
    When a knowledge run start admin starts the run
    And the knowledge run start runner takes the wake
    And a knowledge run start admin cancels the run
    And the knowledge run start timer comes
    Then the knowledge run start pipeline of the run was stopped once as "job cancelled"
    And the knowledge run start run is "completed" and $0.50 counts against the budget
    And the knowledge run start run ended because "canceled"

  Scenario: A run that is past its time limit has its pipeline stopped
    Given a knowledge run start site
    When a knowledge run start admin starts the run
    And the knowledge run start runner takes the wake
    And the knowledge run start run passes its time limit
    And the knowledge run start timer comes
    Then the knowledge run start pipeline of the run was stopped once as "job expired"
    And the knowledge run start run is "failed" and $0.50 counts against the budget
    And the knowledge run start run ended because "expired"

  Scenario: A dry run says the estimate and the room in the budget and starts nothing
    Given a knowledge run start site
    When a knowledge run start admin asks for a dry run
    Then the knowledge run start answer says "The budget has room"
    And the knowledge run start answer says "Nothing was started."
    And no knowledge run start run was made

  Scenario: An editor may not start it
    Given a knowledge run start site
    When a knowledge run start editor starts the run
    Then the knowledge run start is refused
    And no knowledge run start run was made

  Scenario: An agent that quotes no instruction may not start it
    Given a knowledge run start site
    When a knowledge run start agent starts the run without a quote
    Then the knowledge run start is refused
    And no knowledge run start run was made

  Scenario: At the budget nothing starts
    Given a knowledge run start site with a budget of $0.40
    When a knowledge run start admin starts the run
    And the knowledge run start runner takes the wake
    Then the knowledge run start run is "completed" and $0.00 counts against the budget
    And the knowledge run start pipeline was never started

  Scenario Outline: A wake that names a site or a stage starts nothing
    Given a knowledge run start site
    When a knowledge run start admin starts the run
    And the knowledge run start runner takes the wake with "<name>" added to its input
    Then the knowledge run start pipeline was never started

    Examples:
      | name            |
      | publication     |
      | failStage       |
      | stateMachineArn |

  Scenario: A site with no knowledge run is told so
    Given a knowledge run start site that has no pipeline
    When a knowledge run start admin starts the run
    And the knowledge run start runner takes the wake
    Then the knowledge run start run is "failed" and $0.00 counts against the budget
    And the knowledge run start run ended because "not_available"
