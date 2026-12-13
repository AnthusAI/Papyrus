@backend @stories @checklist-gate @coverage
Feature: Every Story's checklist starts with checking what the newsroom already covers
  An agent pitched an angle the newsroom had already covered ("Vibe Journalism"), because nothing in its path asked the archive first and "Add related associations" comes after
  drafting. The Story checklist now opens with "Check existing coverage" (`coverage`): before the pitch or the research is committed, run `papyrus stories coverage`, read the
  Stories it lists, and record what the new evidence adds and one recommendation: update, follow-up or new story. A source the lookup could not check is recorded as not checked,
  never as no prior coverage. The step is separate from the recent-Reference trend scan, on every site.

  Scenario: A new Story's checklist opens with the coverage check, before the choice of the idea
    Given an empty newsroom
    When I run "stories create" with "--title Brand-new-Story"
    Then the procedure command succeeded
    And the checklist item "coverage" is "open"
    And the checklist item "coverage" is the first item of the checklist

  Scenario: The procedure lists the coverage check first
    Given a Story at the "idea" stage
    When I run "stories procedure show" with "story-1"
    Then the first step line of the procedure output is for "coverage"

  Scenario: Recording the check needs a findings note
    Given a Story at the "idea" stage
    And the Story's checklist exists
    When I run "stories steps complete" with "story-1 --step coverage --state done"
    Then the procedure command was refused saying "findings note"
    When the editor's agent runs "stories steps complete story-1 --step coverage --state done --note 'Vibe Journalism covers the Tucson case. Stuff adds the updated police release treated as new. Recommendation: follow-up. Topic clusters NOT CHECKED: free text has no summary vector.'"
    Then the checklist item "coverage" is "done"
    And the checklist item "coverage" has the note "Vibe Journalism covers the Tucson case. Stuff adds the updated police release treated as new. Recommendation: follow-up. Topic clusters NOT CHECKED: free text has no summary vector."

  Scenario: Skipping the check needs a reason
    Given a Story at the "idea" stage
    And the Story's checklist exists
    When I run "stories steps complete" with "story-1 --step coverage --state skipped"
    Then the procedure command was refused saying "needs a reason"
    When I run "stories steps complete" with "story-1 --step coverage --state skipped --reason 'The lead is the archive itself'"
    Then the checklist item "coverage" is "skipped"

  Scenario: Committing research without the check is reminded, not refused
    Given a Story at the "idea" stage
    When I run "stories assign-research" with "--story story-1 --direction Look-into-the-board"
    Then the procedure command succeeded
    And the procedure output has a line starting "skipped" for "coverage"

  Scenario: An open coverage check blocks publishing and names its command
    Given a Story at the "copywriting" stage
    And every required step is closed
    And the checklist item "coverage" is reopened by a person
    When the Story is published by an editor
    Then publishing was refused saying "Check existing coverage"

  Scenario: A published Story is not given the step afterwards
    Given a Story at the "published" stage
    And the Story's checklist was made before the step "coverage" existed
    When the checklist is brought up to date after a change
    Then the checklist has no item for "coverage"

  Scenario: The reporting skill and the guides tell an agent to check coverage before pitching, apart from the trend scan
    Then the reporting skill tells an agent to run "papyrus stories coverage" before it pitches
    And the reporting skill says a source that is NOT CHECKED is never no prior coverage
    And the reporting skill keeps the coverage check separate from the trend scan
    And the guide "find" teaches "papyrus stories coverage"
    And the guide "getting-started" tells an agent to check coverage before it pitches
