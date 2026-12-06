Feature: The Announcements list shows the effort on each Delivery: its edit window, who last edited it and whether a person has touched it
  An editor scanning the list needs to know, for each Delivery, whether its words can still be changed, who changed them last, and whether any person has touched them at all. The
  list says each in words with a Lucide icon beside them, so no line depends on colour. The edit window is open until the Delivery's lock time (its release time when it has no
  separate lock), locked once a version is locked to go, and closed once the Delivery is no longer live. The last editor is the person or the machine that saved the newest version.
  "A person has edited it" is true once any version of the words was saved by a person, even when a later machine version replaced it; "No person has edited it" says the words are
  the machine's alone. The words and marks are said once, in the backend, so the console, the command line and the agents' tools show the same sentences. Nothing here writes.

  Background:
    Given an empty announcement catalog that knows its Stories
    And the clock reads "2026-11-17T09:00:00Z"
    And the Story "slow-water" is at version 3
    And the Story "slow-water" has the title "Slow water" at version 3

  Scenario: A draft nobody has touched says its window is open and that no person has edited it
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:20:00Z" and these Deliveries
      | channel | account  | approval | text                      | lock at              |
      | x       | handle-1 | soft     | Slow water is on shelves. | 2026-11-17T09:15:00Z |
    When the Announcements list is read through the door
    Then the line for "x" "handle-1" shows the edit window "Editing open" with the mark "pencil" until "2026-11-17T09:15:00Z"
    And the line for "x" "handle-1" shows the last editor "Last drafted by the machine" at version 1
    And the line for "x" "handle-1" shows "No person has edited it" with the mark "bot"
    And the question wrote nothing

  Scenario: A Delivery with no separate lock is open until its release time
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:20:00Z" and these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    When the Announcements list is read through the door
    Then the line for "x" "handle-1" shows the edit window "Editing open" with the mark "pencil" until "2026-11-17T09:20:00Z"

  Scenario: A person's save names the person as the last editor and marks the Delivery as touched
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:20:00Z" and these Deliveries
      | channel | account  | approval | text                      | lock at              |
      | x       | handle-1 | soft     | Slow water is on shelves. | 2026-11-17T09:15:00Z |
    And the person "ellie" saves version 1 of the Delivery "x" "handle-1" with the words "Slow water has landed."
    When the Announcements list is read through the door
    Then the line for "x" "handle-1" shows the last editor "Last edited by ellie" at version 2
    And the line for "x" "handle-1" shows "A person has edited it" with the mark "user-pen"

  Scenario: A later machine version does not undo that a person touched the words
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:20:00Z" and these Deliveries
      | channel | account  | approval | text                      | lock at              |
      | x       | handle-1 | soft     | Slow water is on shelves. | 2026-11-17T09:15:00Z |
    And the person "ellie" saves version 1 of the Delivery "x" "handle-1" with the words "Slow water has landed."
    And the machine redrafts version 2 of the Delivery "x" "handle-1" with the words "Slow water is here."
    When the Announcements list is read through the door
    Then the line for "x" "handle-1" shows "A person has edited it" with the mark "user-pen"

  Scenario: A locked Delivery says which version goes
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:20:00Z" and these Deliveries
      | channel | account  | approval | text                      | lock at              |
      | x       | handle-1 | soft     | Slow water is on shelves. | 2026-11-17T09:15:00Z |
    And the person "ellie" approves version 1 of the Delivery "x" "handle-1"
    And the Delivery "x" "handle-1" is locked by the engine at "2026-11-17T09:15:00Z"
    When the Announcements list is read through the door
    Then the line for "x" "handle-1" shows the edit window "Locked: this version goes (version 1)" with the mark "lock" until no time

  Scenario: A Delivery that went out says its editing is closed
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | none     | Slow water is on shelves. |
    And the Delivery "x" "handle-1" has been sent
    When the Announcements list is read through the door
    Then the line for "x" "handle-1" shows the edit window "Editing closed" with the mark "lock" until no time

  Scenario: Every effort mark is an icon the console draws
    Then the console's table of marks holds every mark the backend can say
