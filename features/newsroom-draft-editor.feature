@brand-agnostic
Feature: The newsroom's draft editor shows a Delivery's draft the way its channel will show it and saves new versions
  An editor opens a Delivery's draft from the Announcements list. The editor shows the words, the way the channel will show them (X shows the weight against its limit and the card its
  link makes; email shows the subject and the line a reader sees first) and the checks that apply, so the editor and the command line give the same answer. Editing the words
  updates the preview as they are typed, and nothing is saved until the editor saves. A save names the version the editor read and makes the next one, which is the editor's own and
  pinned: the versions are kept. If the Delivery has moved on while the editor worked, the save is refused in plain words, naming who saved the newer version, and the words typed
  stay. Every state is a mark and words together, never colour alone. These scenarios run in the demo workspace, which holds seeded Deliveries, names no real account or address and
  sends nothing: X stays off.

  Scenario: An editor opens an X draft and sees it as X will show it
    Given I open the X draft in the draft editor at 1440 by 1000
    Then the draft editor should say it is "Version 1" drafted by "Drafted by the machine"
    And the words should read "Slow water is on shelves. https://machines.example/slow-water"
    And the preview should show the X weight "49 of 280"
    And the preview should show the card for "https://machines.example/slow-water"
    And the check "Length" should show "Passed" with a mark
    And the check "Writing rules" should show "Passed" with a mark
    And the preview should say "Every check passed"
    And a rule that needs judgement should be listed as not checked here

  Scenario: Editing the words updates the preview and the checks before anything is saved
    Given I open the X draft in the draft editor at 1440 by 1000
    When I replace the words with "Slow water, we believe, is on shelves."
    Then the preview should show the X weight "38 of 280"
    And the check "Writing rules" should show "Failed" with a mark
    And the check "Writing rules" should say "Avoid"
    And the preview should say "A check failed"
    And the editor should say there are unsaved changes that make version 2
    And the versions should list only version 1

  Scenario: A post over the X limit says by how much
    Given I open the X draft in the draft editor at 1440 by 1000
    When I replace the words with 300 letters
    Then the check "Length" should show "Failed" with a mark
    And the check "Length" should say "Too long for X by 20 characters"

  Scenario: An editor saves a new version and the versions are kept
    Given I open the X draft in the draft editor at 1440 by 1000
    When I replace the words with "Slow water, said plainly. https://machines.example/slow-water"
    And I save a new version
    Then the draft editor should say "Saved as version 2"
    And the draft editor should say it is "Version 2" drafted by "Edited by Preview editor"
    And the versions should list version 2 as the newest and version 1 as well
    And the editor should say these are the words of version 2
    And the save button should be disabled

  Scenario: A save that the Delivery has moved past is refused in plain words and the words stay
    Given I open the X draft in the draft editor at 1440 by 1000
    And another editor "Sierra" saves the words "Sierra got there first." as the next version
    When I replace the words with "My words, written while Sierra saved."
    And I save a new version
    Then the draft editor should say "Not saved. You were editing version 1, and version 2 was saved by Sierra"
    And the words should read "My words, written while Sierra saved."
    And the versions should list only version 1
    And the draft editor should offer to open the newest version

  Scenario: After a refused save the editor opens the newest version
    Given I open the X draft in the draft editor at 1440 by 1000
    And another editor "Sierra" saves the words "Sierra got there first." as the next version
    When I replace the words with "My words, written while Sierra saved."
    And I save a new version
    And I choose to open the newest version
    Then the words should read "Sierra got there first."
    And the draft editor should say it is "Version 2" drafted by "Edited by Sierra"

  Scenario: An email draft shows the subject and the line a reader sees first
    Given I open the email draft in the draft editor at 1440 by 1000
    Then the preview should show the email subject "This week on Machines"
    And the preview should show the email preview line "Two Stories this week: the harbor safety review and the lighthouse keepers' archive."

  Scenario: A newsletter issue says which Stories it left out, and why
    Given I open the email draft in the draft editor at 1440 by 1000
    Then the issue should list 5 Stories as left out
    And the issue should say "The harbor pilot who retired twice" was left out as "Removed by a person" because "We ran one like it last week", with a mark
    And the issue should say "Harbor safety, a second look" was left out as "A duplicate of a Story in the issue" because "A duplicate of The harbor safety review", with a mark
    And the issue should say "A tide gauge learns to forecast" was left out as "Already sent in an earlier issue", with a mark
    And the issue should say "The quiet buoy" was left out as "Under the three-star floor", with a mark
    And only "The harbor pilot who retired twice" should offer to be restored

  Scenario: An editor restores a Story a person removed
    Given I open the email draft in the draft editor at 1440 by 1000
    When I restore "The harbor pilot who retired twice" to the issue
    Then the issue should list 4 Stories as left out
    And the words should contain "The harbor pilot who retired twice"
    And the draft editor should say it is "Version 2" drafted by "Edited by Preview editor"

  Scenario: Nothing is restored over words an editor has not saved
    Given I open the email draft in the draft editor at 1440 by 1000
    When I replace the words with "My own issue, not saved yet."
    Then no left out Story should offer to be restored
    And the left out list should say "Save or discard your changes to restore a Story."

  Scenario: A draft that is not a newsletter issue has no left out list
    Given I open the X draft in the draft editor at 1440 by 1000
    Then there should be no left out list

  Scenario: The left out list fits a phone
    Given I open the email draft in the draft editor at 390 by 800
    Then the draft editor should not scroll sideways
    And the issue should list 5 Stories as left out

  Scenario: An editor opens the draft from the Announcements list
    Given I open the announcements page at 1440 by 1000
    When I choose "Open the draft" on the overdue X line
    Then the draft editor should say it is "Version 1" drafted by "Drafted by the machine"

  Scenario: The editor fits a phone
    Given I open the X draft in the draft editor at 390 by 800
    Then the draft editor should not scroll sideways
    And the preview should show the X weight "49 of 280"
