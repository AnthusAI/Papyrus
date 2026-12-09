Feature: The newsroom's draft editor reads a Delivery's versions and its channel preview through the announcements doors
  The draft editor is a page in the newsroom, so it reaches the same operations the command line and the agents call (announcements_versions, announcements_preview and
  announcements_draft) through the console's doors, as the signed-in person. Reading the versions and previewing words are reads, so they go through the read door for editors and
  admins and write nothing. Saving the next version is a person's decision about one Delivery, so it goes through the write door, which writes with the service's own role. Each
  operation is run through its own door: the read door refuses a save and says which door takes it. A save names the version it replaces, so a stale one is refused with the
  version that replaced it, ready for the editor to read again.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-11-17T09:00:00Z"
    And the Story "slow-water" is at version 3
    And the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                                                          |
      | x       | handle-1 | soft     | Slow water is on shelves. https://machines.example/slow-water |

  Scenario: An editor reads the versions of a Delivery through the read door
    When an editor asks the announcements read door for the versions of the Delivery "x" "handle-1"
    Then the read door answered ok
    And the read door's listing shows 1 versions
    And the read door wrote nothing

  Scenario: An editor reads the words of one version through the read door
    When an editor asks the announcements read door for version 1 of the Delivery "x" "handle-1"
    Then the read door gave the words "Slow water is on shelves. https://machines.example/slow-water"

  Scenario: An editor previews words that are not saved yet through the read door
    When an editor asks the announcements read door to preview the words "Slow water, said plainly." for the Delivery "x" "handle-1"
    Then the read door answered ok
    And the read door's preview is for the channel "x" and says "25 of 280"
    And the read door's preview was not saved
    And the read door wrote nothing

  Scenario: Someone who is not an editor or an admin is refused the preview
    When a signed-in reader asks the announcements read door to preview the Delivery "x" "handle-1"
    Then the read door refused with "not_authorized"

  Scenario: The read door does not take a save and says which door does
    When an editor asks the announcements read door to save the words "Slow water, said plainly." over version 1 of the Delivery "x" "handle-1"
    Then the read door refused with "invalid_input"
    And the read door's refusal says "announcements_draft is run through announcementsWrite, not announcementsRead"
    And the read door wrote nothing

  Scenario: An editor saves the next version through the write door and reads it back
    When an editor asks the announcements write door to save the words "Slow water, said plainly." over version 1 of the Delivery "x" "handle-1"
    Then the editor's write door answered ok with the status "saved" and version 2
    When an editor asks the announcements read door for version 2 of the Delivery "x" "handle-1"
    Then the read door gave the words "Slow water, said plainly."

  Scenario: A stale save through the write door says which version replaced the one that was read
    Given the person "sierra" saves version 1 of the Delivery "x" "handle-1" with the words "Sierra's words."
    When an editor asks the announcements write door to save the words "Ellie's words." over version 1 of the Delivery "x" "handle-1"
    Then the editor's write door refused with "stale_version" naming version 2

  Scenario: An editor stops a Delivery that has not gone through the write door, from Today
    When an editor asks the announcements write door to stop the Delivery "x" "handle-1"
    Then the editor's write door answered ok with the Delivery withdrawn by "ellie"
    And the Delivery "x" "handle-1" is withdrawn

  Scenario: Someone who is not an editor or an admin cannot stop a Delivery
    When a signed-in reader asks the announcements write door to stop the Delivery "x" "handle-1"
    Then the read door refused with "not_authorized"
    And the Delivery "x" "handle-1" is not withdrawn
