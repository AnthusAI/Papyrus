Feature: A signed-in editor's Delivery writes go through the announcements write door
  A Delivery is the pipeline's record: a person's own credential may not write it. So when an editor or admin signed in with papyrus login stops, releases or retries a Delivery, or
  records a post made by hand, the command hands the call to the announcements write door, which checks who is asking and writes with the service's own role. The Delivery then says
  it was done by that person. A Delivery that is blocked because the check of its link failed has sent nothing, so it can be withdrawn like any Delivery that has not gone.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-12-08T09:00:00Z"
    And the Story "slow-water" is at version 3
    And the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                                                          |
      | x       | handle-1 | soft     | Slow water is on shelves. https://machines.example/slow-water |

  Scenario: A signed-in editor withdraws a Delivery that has not gone
    When the signed-in editor "ellie" withdraws the Delivery "x" "handle-1" with the papyrus command
    Then the command answered with the Delivery withdrawn by "ellie"
    And the Delivery "x" "handle-1" is withdrawn
    And the Delivery "x" "handle-1" history says it was withdrawn by "ellie"
    And the editor's own credential wrote no Delivery

  Scenario: A signed-in editor withdraws a Delivery blocked because its link check failed
    Given the Delivery "x" "handle-1" is blocked because the check of its link failed
    When the signed-in editor "ellie" withdraws the Delivery "x" "handle-1" with the papyrus command
    Then the command answered with the Delivery withdrawn by "ellie"
    And the Delivery "x" "handle-1" is withdrawn
    And the Delivery "x" "handle-1" history says it was withdrawn by "ellie"
    And the editor's own credential wrote no Delivery

  Scenario: A signed-in editor tries a failed Delivery again
    Given the Delivery "x" "handle-1" failed to send
    When the signed-in editor "ellie" retries the Delivery "x" "handle-1" with the papyrus command
    Then the Delivery "x" "handle-1" is "ready"
    And the editor's own credential wrote no Delivery

  Scenario: A signed-in editor releases a Delivery
    When the signed-in editor "ellie" releases the Delivery "x" "handle-1" with the papyrus command
    Then the Delivery "x" "handle-1" history names "ellie"
    And the editor's own credential wrote no Delivery
