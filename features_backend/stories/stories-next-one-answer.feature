@checklist-gate
Feature: "papyrus stories procedure show" gives one answer about what remains
  The Story's stored checklist is the record of what was done, so "papyrus stories procedure show" reads every step's state from it.
  The records (the research packet, the outline, the draft, the copy-edit check) only add a hint where they differ; they never
  contradict a step's state. A review lens or the copy edit that was recorded done against an earlier version of the Story is
  shown as stale when a rewrite came after it (a tweak keeps it done), with the version it was recorded against, and it still remains until it is recorded again for the current
  version. One list says what remains, and its count always agrees with the checklist progress.

  Scenario: The next-steps command shows a review recorded against an earlier version as stale
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read as a reader would."
    And a new version of the Story is saved as a rewrite
    When I run "stories procedure show" with "story-1"
    Then the procedure output has a "step" line for "review_people" showing "stale"

  Scenario: A published Story with a step still open says so instead of saying nothing is left
    Given a Story at the "published" stage
    And the Story's checklist exists
    And the checklist item "review_people" is reopened by a person
    When I run "stories procedure show" with "story-1"
    Then the procedure output has an "open" line naming "review_people"
    And the procedure output has a "publishing" line saying "blocked by"
    And the procedure output has a "publishing" line saying "review_people"
    And the procedure output does not mention "nothing: every live step is closed"

  # The scenarios below read the full view of the procedure (the stored checklist beside the records) from the library that builds it: the grammar's
  # next-steps answers an editor's compact view and does not print the remaining, lens, version and hint rows.
  Scenario: Step rows agree with the stored items when the records cannot prove a manual step
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read as a reader would."
    And the review step "review_reader_agents" is done with the note "Page reads cleanly as text."
    And the review step "review_search" is done with the note "Title and description fit."
    And the review step "review_social" is done with the note "Card title is clear."
    And the review step "concepts" is done with the note "Tagged: Surveillance."
    And the checklist item "related_content" is marked "skipped" by the person "Ryan" with the reason "Nothing fits this one."
    When the full procedure view of the Story is read
    Then the procedure output has a "step" line for "review_people" showing "done"
    And the procedure output has a "step" line for "review_social" showing "done"
    And the procedure output has a "step" line for "concepts" showing "done"
    And the procedure output has a "step" line for "related_content" showing "skipped"
    And every step line agrees with its item line
    And the procedure output has no "remaining" line for "review_people"
    And the procedure output has no "remaining" line for "concepts"
    And the procedure output has no "lens" line

  Scenario: What remains is one ordered list whose count agrees with the progress
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read as a reader would."
    When the full procedure view of the Story is read
    Then the procedure output has a "status" line reading "blocked"
    And the "remaining" lines are in order "direction, research, outline, copy_edit, illustration, fact_check, review_reader_agents, review_search, review_social, concepts, publish"
    And the "status" line counts as many as there are "remaining" lines
    And the procedure output mentions "4/15"
    And the procedure output has a "next" line for "direction"

  Scenario: A review recorded against an earlier version is stale
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read as a reader would."
    And a new version of the Story is saved as a rewrite
    When the full procedure view of the Story is read
    Then the procedure output has a "step" line for "review_people" showing "stale"
    And the procedure output has a "version" line for "review_people" saying "STALE: recorded against v1, story is now v2"
    And the procedure output has a "remaining" line for "review_people"
    And the procedure output has a "lens" line for "review_people"
    And the procedure output has an "item" line for "review_people" showing "done"
    And the procedure output mentions "1 stale"

  Scenario: A skipped or not-applicable answer is not stale after a new version, and a skip says which version it was made on
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the checklist item "review_search" is marked "skipped" by the person "Ryan" with the reason "Not for search"
    And a new version of the Story is saved
    When the full procedure view of the Story is read
    Then the procedure output has a "step" line for "review_search" showing "skipped"
    And the procedure output has a "version" line for "review_search" saying "carried: skipped on v1"
    And the procedure output has no "remaining" line for "review_search"

  Scenario: A copy edit recorded for an earlier version is stale until the check of the current version passes
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the checklist item "copy_edit" is marked "done" by the person "Ryan" with the reason "Checked v1"
    And a new version of the Story is saved as a rewrite
    When the full procedure view of the Story is read
    Then the procedure output has a "step" line for "copy_edit" showing "stale"
    And the procedure output has a "version" line for "copy_edit" saying "STALE: recorded against v1, story is now v2"
    When a finished check of the current version with no violation passes
    And the full procedure view of the Story is read
    Then the procedure output has a "step" line for "copy_edit" showing "done"
    And the procedure output has a "version" line for "copy_edit" saying "the records prove it for v2"
    And the procedure output has no "remaining" line for "copy_edit"

  Scenario: Recording the review again clears the stale mark
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read as a reader would."
    And a new version of the Story is saved
    When I run "stories steps complete" with "story-1 --step review_people --state done --note 'Read v2 again.'"
    And the full procedure view of the Story is read
    Then the procedure output has a "step" line for "review_people" showing "done"
    And the procedure output has a "version" line for "review_people" saying "recorded against v2"
    And the procedure output has no "remaining" line for "review_people"

  Scenario: A review recorded before versions were tracked is placed by its time
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read as a reader would."
    And the step "review_people" has no recorded version
    When the full procedure view of the Story is read
    Then the procedure output has a "version" line for "review_people" saying "inferred from the time it was recorded"

  Scenario: Nothing remains when every step is done
    Given a Story at the "review" stage
    And every step of the Story is closed
    When the full procedure view of the Story is read
    Then the procedure output has a "status" line reading "complete"
    And the procedure output mentions "15/15"
    And the procedure output has no "remaining" line
    And the procedure output has no "next" line
    And the procedure output has no "lens" line

  Scenario: Only publishing is left
    Given a Story at the "review" stage
    And every step of the Story is closed except publishing
    When the full procedure view of the Story is read
    Then the procedure output has a "status" line reading "ready"
    And the "remaining" lines are in order "publish"

  Scenario: The records only hint when they differ from the checklist
    Given a Story at the "reporting" stage
    And an Assignment on the Story with a direction
    And the Story's checklist exists
    And the Assignment has a research packet
    When the full procedure view of the Story is read
    Then the procedure output has a "step" line for "research" showing "not_done"
    And the procedure output has a "hint" line for "research"
    And the procedure output has a "remaining" line for "research"

  Scenario: The JSON answer carries the same status, remaining list and versions
    Given a Story at the "review" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read as a reader would."
    And a new version of the Story is saved as a rewrite
    When the full procedure view of the Story is read as JSON
    Then the JSON answer has the status "blocked" and lists "review_people" as stale
