Feature: A signed-in editor records a post made by hand through the announcements write door
  A person's own credential may not write a Delivery, so recording the address of a manual post goes through the announcements write door, which writes with the service's
  own role. The Delivery reads sent and its attempt log names the editor who posted it.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-11-17T09:00:00Z"
    And the Story "slow-water" is at version 3
    And the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:00:00Z" and these Deliveries
      | channel | account | approval | mode   | state   | text                                  |
      | x       | ryan    | none     | manual | drafted | A look at how slow water shapes stone |
    And one worker serves the channel "x" account "ryan"

  Scenario: A signed-in editor records the address of a post made by hand
    Given the words of the Delivery "x" "ryan" are checked against the Story titled "A look at how slow water shapes stone"
    When the signed-in editor "ellie" records the address "https://example.org/ryan/status/1" for the Delivery "x" "ryan" with the papyrus command
    Then the Delivery "x" "ryan" is sent with the address "https://example.org/ryan/status/1"
    And the attempt log of the Delivery "x" "ryan" names "ellie"
    And the editor's own credential wrote no Delivery
