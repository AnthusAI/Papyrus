@checklist-gate
Feature: A checklist step's record says whether it needs a note
  Marking some steps done needs a short findings note: the review steps of the default procedure, and every step a site adds to its own procedure.
  The newsroom shows the note box from the step's own record, so the record of each step carries that rule next to its name and order. A step written
  before records carried the rule gets it once, in place, when its Story's checklist is next brought up to date or when the checklist backfill runs.

  Scenario: A new step of the site's own is recorded as needing a note
    Given a Story at the "review" stage
    And a site whose procedure is choose, draft, a step of its own "label_check" at the "review" stage, and publish
    When the Story's checklist is brought up to date
    Then the record of the step "label_check" says a findings note is needed
    And the record of the step "draft" says no findings note is needed

  Scenario: A review step of the default procedure is recorded as needing a note
    Given a Story at the "review" stage
    When the Story's checklist is brought up to date
    Then the record of the step "review_people" says a findings note is needed
    And the record of the step "choose" says no findings note is needed

  Scenario: An older step gets the rule in place when the checklist is next brought up to date
    Given a Story at the "review" stage
    And a site whose procedure is choose, draft, a step of its own "label_check" at the "review" stage, and publish
    And the Story's checklist exists
    And the step records were written before they said whether a note is needed
    When the Story's checklist is brought up to date
    Then the record of the step "label_check" says a findings note is needed
    And the step "label_check" still has 1 version

  Scenario: The checklist backfill gives every older step the rule and counts them
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the step records were written before they said whether a note is needed
    When I run "stories backfill-checklists" with "--page-size 25"
    Then the procedure command succeeded
    And the record of the step "review_social" says a findings note is needed
    And the procedure output mentions "note_rule_recorded_on_items 15"

  Scenario: A dry run of the backfill counts the older steps and changes none
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the step records were written before they said whether a note is needed
    When I run "stories backfill-checklists" with "--dry-run"
    Then the procedure output mentions "note_rule_recorded_on_items 15"
    And the record of the step "review_social" does not say whether a note is needed

  Scenario: The backfill asked only for the rule gives a Story with no checklist no steps
    Given a Story at the "review" stage
    When I run "stories backfill-checklists" with "--only-note-rule"
    Then the procedure command succeeded
    And the procedure output mentions "created_items 0"
    And the procedure output mentions "done_by_evidence 0"
    And the procedure output mentions "note_rule_recorded_on_items 0"

  Scenario: The backfill asked only for the rule records it on the steps a Story already has
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the step records were written before they said whether a note is needed
    When I run "stories backfill-checklists" with "--only-note-rule"
    Then the procedure command succeeded
    And the record of the step "review_social" says a findings note is needed
    And the step "review_social" still has 1 version
    And the procedure output mentions "created_items 0"
    And the procedure output mentions "note_rule_recorded_on_items 15"

  Scenario: The rule stays on the record when the step changes
    Given a Story at the "review" stage
    And a site whose procedure is choose, draft, a step of its own "label_check" at the "review" stage, and publish
    And the Story's checklist exists
    When I run "stories steps complete" with "story-1 --step label_check --state done --note Label-is-on-the-page"
    Then the procedure command succeeded
    And the checklist item "label_check" is "done"
    And the record of the step "label_check" says a findings note is needed
