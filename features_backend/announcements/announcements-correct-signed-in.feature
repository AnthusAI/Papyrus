Feature: A signed-in editor's correction goes through the announcements write door
  A correction writes a new Delivery and the relation that joins it to the old one, and a person's own credential may not write Deliveries. So when an editor signed in
  with papyrus login corrects a post that went, the command hands the words to the announcements write door. The door checks who is asking, checks the words as a new
  Delivery's are (against the Story, with the function's own model key), and writes with the service's own role. The new Delivery says it was written by that person.
  Words that fail the checks write nothing.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-11-17T09:00:00Z"
    And the Story "slow-water" is at version 3
    And the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:00:00Z" and these Deliveries
      | channel | account  | approval | text                                  |
      | x       | handle-1 | none     | A look at how slow water shapes stone |
    And one worker serves the channel "x" account "handle-1"
    And the fact check supports what the Story titled "A look at how slow water shapes stone" says

  Scenario: A signed-in editor corrects a post that went
    Given the worker sends the Delivery "x" "handle-1"
    When the signed-in editor "ellie" corrects the Delivery "x" "handle-1" with the text "Slow water shapes stone, corrected" with the papyrus command
    Then the correction was written as generation 2 by "ellie"
    And the Delivery "x" "handle-1" generation 1 is superseded by generation 2
    And generation 2 of "x" "handle-1" is linked to generation 1 by a supersedes relation
    And the editor's own credential wrote no Delivery

  Scenario: A correction of an X post waits for a person to read it
    Given the worker sends the Delivery "x" "handle-1"
    When the signed-in editor "ellie" corrects the Delivery "x" "handle-1" with the text "Slow water shapes stone, corrected" with the papyrus command
    Then generation 2 of "x" "handle-1" is under hard review and waits for approval

  Scenario: Words the fact check does not support write nothing
    Given the worker sends the Delivery "x" "handle-1"
    And the fact check supports nothing
    When the signed-in editor "ellie" corrects the Delivery "x" "handle-1" with the text "Slow water shapes stone, corrected" with the papyrus command
    Then the correction was refused with "checks_failed"
    And the catalog holds 1 Delivery
