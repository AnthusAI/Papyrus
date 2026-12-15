@checklist-gate
Feature: A text edit reopens the steps that reviewed the old text
  Ryan, 2026-12-15, asked whether a text edit should reopen the steps that reviewed the old text, the copy edit, the review checks and any old skips, and answered
  "Yes". A step whose answer is about the text (the copy edit and the four review lenses, whether recorded done or skipped) records the version it was closed
  for. When a later version edits the text (a title, dek, blurb or body word, as story_change_kind judges it), the next checklist sync reopens the step with a
  note saying which edit reopened it, and the publish gate refuses it like any open step. A picture-only or metadata-only version keeps the answers (PPY-a2c230).
  A skip or a done answer with no recorded version cannot be compared with an earlier text, so it reopens on the next text edit. The reopen is computed once, when
  the version is saved, and never when the Story is read.

  Scenario: A text edit reopens a done review and the gate refuses the edited text
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with its text edited
    When the checklist is brought up to date after a change
    Then the checklist item "review_people" is "open"
    And the checklist item "review_people" was changed by the system "Automatically, the text was edited after the review"
    And the checklist item "review_people" has the note "Reopened: version 2 edits the text that the review on version 1 was for (findings then: Read for readers: clear.)."
    When every required step except the review of readers is closed
    And the Story is published by an editor
    Then publishing was refused with the code "checklist-open" saying "Reviewed for readers (review_people)"

  Scenario: Each review lens reopens, not only one
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_reader_agents" is done with the note "Read as an agent: clear."
    And the review step "review_search" is done with the note "Search: clear."
    And the review step "review_social" is done with the note "Social card: clear."
    And the Story is saved as version 2 with its text edited
    When the checklist is brought up to date after a change
    Then the checklist item "review_reader_agents" is "open"
    And the checklist item "review_search" is "open"
    And the checklist item "review_social" is "open"

  Scenario: A picture-only change keeps a done review
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with only its picture changed
    When the checklist is brought up to date after a change
    Then the checklist item "review_people" is "done"

  Scenario: A version with nothing changed keeps a done review
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with nothing changed
    When the checklist is brought up to date after a change
    Then the checklist item "review_people" is "done"

  Scenario: A skip with no recorded version reopens on the next text edit
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the checklist item "review_search" is marked "skipped" by the person "Ryan" with the reason "Legacy Story, read before the checklist"
    And the step "review_search" has no recorded version
    And the Story is saved as version 2 with its text edited
    When the checklist is brought up to date after a change
    Then the checklist item "review_search" is "open"
    And the checklist item "review_search" has the note "Reopened: version 2 edits the text, and the skip on this step has no recorded version to show it was for this text (reason given then: Legacy Story, read before the checklist)."

  Scenario: A skip with no recorded version stays through a change that is not a text edit
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the checklist item "review_search" is marked "skipped" by the person "Ryan" with the reason "Legacy Story, read before the checklist"
    And the step "review_search" has no recorded version
    And the Story is saved as version 2 with only its picture changed
    When the checklist is brought up to date after a change
    Then the checklist item "review_search" is "skipped"

  Scenario: Reading the Story reopens nothing
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with its text edited
    When the full procedure view of the Story is read as JSON
    Then the full view wrote no records
    And the full procedure view shows "review_people" as "stale" with the freshness starting "STALE"
