Feature: An operator can send a decision again to one publication under the current run
  A story can be decided for a publication under an earlier run of the Cyclotron. Editors vote on its Reference, but the current run
  holds no decision for the story, so it cannot learn from those votes when it retrains. The router's redecide task sends `decide` for
  the named stories to one publication's binding under the current run, through the same decide code and the same request id rules as
  any decision, so a repeat is the same request. It adds only the Cyclotron decision: the story's route, its delivery and the Reference's
  curation stay as they are, and the editor's vote goes to the Cyclotron again, against the new decision.

  Scenario: Only the named publication is asked, and the story's route is left as it is
    Given a story decided and delivered for three publications under an earlier run
    When an operator redecides the story for one publication under the current run
    Then the Cyclotron was asked to decide it for that publication only
    And the story's route and delivery were not changed
    And the new decision is recorded in its own row

  Scenario: A repeat sends nothing and delivers nothing
    Given a story decided and delivered for three publications under an earlier run
    When an operator redecides the story for one publication under the current run
    And an operator redecides the story for one publication under the current run
    Then the Cyclotron was asked to decide it for that publication only once more

  Scenario: A story already decided under the current run is not asked again
    Given a story decided and delivered for three publications under an earlier run
    When an operator redecides the story without the run having changed
    Then the Cyclotron was not asked again

  Scenario: The editor's vote goes again against the new decision, once
    Given a story decided and delivered for three publications under an earlier run
    And editors have voted on its References and the votes were sent
    When an operator redecides the story for one publication under the current run
    And the feedback pass runs
    Then only the vote on the redecided publication was sent again
    And the next feedback pass sends nothing
