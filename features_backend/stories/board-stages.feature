@development-gate
Feature: The Story board is idea, reporting, review, published, held and spiked
  Reporting is story development: research, outline, draft, copy edit, illustration and typesetting are checklist steps there. A Story enters review only once
  every development step is closed. Review holds the remaining checks and a person's review, which is still a review request and never a stage value.
  Assignment, copywriting, illustration and typesetting are gone as stages, with no alias and no hint, and a one-time migration moves the Stories still on them.

  Scenario: A Story with open development steps is refused review, naming what is open
    Given a Story at the reporting stage with its checklist
    When the Story is moved to review
    Then the stage move is refused saying "not ready for review"
    And the stage refusal names the open steps "research, outline, draft, copy_edit, illustration"
    And the Story is still at the reporting stage

  Scenario: A Story whose development steps are all closed enters review
    Given a Story at the reporting stage with its checklist
    And every development step is closed
    When the Story is moved to review
    Then the Story is at the review stage
    And the checklist item "fact_check" is still open

  Scenario: The checks of the review stage do not keep a Story out of review
    Given a Story at the reporting stage with its checklist
    And every development step is closed
    Then the review steps are open and the Story can still enter review

  Scenario Outline: An old stage name is refused with no hint
    Given a Story at the reporting stage with its checklist
    When the Story is moved to "<old>"
    Then the stage move is refused saying "Unknown content item stage"
    And the stage refusal has no suggestion

    Examples:
      | old          |
      | assignment   |
      | copywriting  |
      | illustration |
      | typesetting  |

  Scenario: The migration moves old stages to reporting, or to review when development is done
    Given Stories left on the old stages: one with open development steps, one with every development step closed, and one already on reporting
    When the board stages migration runs as a dry run
    Then it plans 2 Stories, 1 to reporting and 1 to review, and writes nothing
    When the board stages migration runs with apply
    Then the Story with open steps is at reporting and the finished one is at review
    And a second run plans nothing

  Scenario: The migration finds a Story on an old stage that the head stage index does not hold
    Given a Story left on the old stage "typesetting" whose row carries no head stage key
    When the board stages migration runs as a dry run
    Then it plans that Story for reporting
    When the board stages migration runs with apply
    Then that Story is at reporting and its row carries the head stage key "reporting"

  Scenario: The checklist steps the migration writes are no step change, so no agent that listens for a step is woken
    Given a Story left on the old stage "typesetting" that never got a checklist
    When the board stages migration runs as a dry run
    And the board stages migration runs with apply
    Then the Story has a checklist with open steps and a step the records already prove done
    And the change feed makes no change of any step the migration wrote, open or done
    When an agent closes the research step of that Story afterwards
    Then the change feed makes a step change of it
