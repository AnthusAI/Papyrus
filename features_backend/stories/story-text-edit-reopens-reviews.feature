@checklist-gate
Feature: A rewrite reopens the steps that reviewed the old text, and a tweak does not
  Ryan, 2026-12-15, first approved that any text edit reopens the steps that reviewed the old text. The same day he replaced that rule: "Just in general, not just
  pictures, but in general, we should be able to make little tweaks to articles without redoing the whole entire checklist. That's just not practical or reasonable."
  A saved version is a tweak unless the person or agent saving it says it is a rewrite (its claims, argument or structure changed); no word count decides. A step whose
  answer is about the text (the copy edit and the four review lenses, whether recorded done or skipped) records the version it was closed for. When a later version
  that is a rewrite edits the text (a title, dek, blurb or body word, as story_change_kind judges it), or a rewrite lies anywhere in the chain of versions since the
  answer was recorded, the checklist sync reopens the step with a note saying which edit reopened it, and the publish gate refuses it like any open step. A tweak, a
  picture-only version or a metadata-only version keeps the answers, on a live Story and on a draft. A skip or a done answer with no recorded version cannot be compared
  with an earlier text, so it reopens on the next rewrite. The reopen is computed once, when the version is saved, and never when the Story is read.

  Scenario: A rewrite reopens a done review and the gate refuses the rewritten text
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with its text rewritten
    When the checklist is brought up to date after a change
    Then the checklist item "review_people" is "open"
    And the checklist item "review_people" was changed by the system "Automatically, the text was edited after the review"
    And the checklist item "review_people" has the note "Reopened: version 2 edits the text that the review on version 1 was for (findings then: Read for readers: clear.)."
    When every required step except the review of readers is closed
    And the Story is published by an editor
    Then publishing was refused with the code "checklist-open" saying "Reviewed for readers (review_people)"

  Scenario: A rewrite reopens each review lens, not only one
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_reader_agents" is done with the note "Read as an agent: clear."
    And the review step "review_search" is done with the note "Search: clear."
    And the review step "review_social" is done with the note "Social card: clear."
    And the Story is saved as version 2 with its text rewritten
    When the checklist is brought up to date after a change
    Then the checklist item "review_reader_agents" is "open"
    And the checklist item "review_search" is "open"
    And the checklist item "review_social" is "open"

  Scenario: A tweak of the text keeps a done review
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with its text edited
    When the checklist is brought up to date after a change
    Then the checklist item "review_people" is "done"

  Scenario: A tweak of the text keeps a skip
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the checklist item "review_search" is marked "skipped" by the person "Ryan" with the reason "Short notice"
    And the Story is saved as version 2 with its text edited
    When the checklist is brought up to date after a change
    Then the checklist item "review_search" is "skipped"

  Scenario: A tweak saved after a rewrite does not undo the rewrite
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with its text rewritten
    And the Story is saved as version 3 with its text edited
    When the checklist is brought up to date after a change
    Then the checklist item "review_people" is "open"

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

  Scenario: A skip with no recorded version reopens on the next rewrite
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the checklist item "review_search" is marked "skipped" by the person "Ryan" with the reason "Legacy Story, read before the checklist"
    And the step "review_search" has no recorded version
    And the Story is saved as version 2 with its text rewritten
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
    And the Story is saved as version 2 with its text rewritten
    When the full procedure view of the Story is read as JSON
    Then the full view wrote no records
    And the full procedure view shows "review_people" as "stale" with the freshness starting "STALE"
