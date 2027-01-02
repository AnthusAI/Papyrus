@checklist-gate
Feature: A review done for one version stays done when a later version changes only pictures
  A step that reads the text (the copy edit and the four review lenses) is done for one version of a Story, and a newer version normally makes it stale. A
  revision whose text is the same, once the image directives and the front matter picture fields (the cover, its alt text, credit and caption) are set
  aside, has nothing new to review: the steps keep their done state, and the procedure view says it was carried from the version it was done for. An edit to
  a word of the text, a title, a dek or a blurb makes the steps stale only when the version that edits it was saved as a rewrite (Ryan, 2026-12-15: "we should be able
  to make little tweaks to articles without redoing the whole entire checklist"); a tweak, the default of every save, keeps them done. The comparison is the one skips use (the text fingerprint of
  story_change_kind), so putting a picture on a published Story does not reopen six checklist steps for a person to close by hand.

  Scenario: A cover change keeps a done review done
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with only its picture changed
    When the full procedure view of the Story is read as JSON
    Then the full procedure view shows "review_people" as "done" with the freshness starting "carried: done on v1"
    And the full procedure view does not list "review_people" among the remaining steps

  Scenario: An inline picture added to the body keeps a done review done
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with an image line added to its body
    When the full procedure view of the Story is read as JSON
    Then the full procedure view shows "review_people" as "done" with the freshness starting "carried: done on v1"

  Scenario: A tweak of the text keeps a done review done
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with its text edited
    When the full procedure view of the Story is read as JSON
    Then the full procedure view shows "review_people" as "done" with the freshness starting "carried: done on v1; the versions since are tweaks"
    And the full procedure view does not list "review_people" among the remaining steps

  Scenario: A rewrite of the text makes a done review stale
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with its text rewritten
    When the full procedure view of the Story is read as JSON
    Then the full procedure view shows "review_people" as "stale" with the freshness starting "STALE"
    And the full procedure view lists "review_people" among the remaining steps

  Scenario: A tweak after a rewrite still leaves the review stale
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with its text rewritten
    And the Story is saved as version 3 with its text edited
    When the full procedure view of the Story is read as JSON
    Then the full procedure view shows "review_people" as "stale" with the freshness starting "STALE"
    And the full procedure view lists "review_people" among the remaining steps

  Scenario: A rewrite after a picture-only version still makes the review stale
    Given a Story at the "copywriting" stage
    And the Story's checklist exists
    And the review step "review_people" is done with the note "Read for readers: clear."
    And the Story is saved as version 2 with only its picture changed
    And the Story is saved as version 3 with its text rewritten
    When the full procedure view of the Story is read as JSON
    Then the full procedure view shows "review_people" as "stale" with the freshness starting "STALE"
