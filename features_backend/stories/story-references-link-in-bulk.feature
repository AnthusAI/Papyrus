Feature: An operator links Stories to their References in bulk, with the declared provenance
  Linking a Story to a Reference is an editor's action, and an operator with only AWS credentials has no editor session. Repairing a source that a newsroom
  holds twice (the same TTAB decision at two addresses) means linking dozens of Stories to the Reference that should have held them. The operator command takes
  a list of Story and Reference pairs with a role, checks every pair first with the editor path's own refusals, writes nothing at all if one pair is refused,
  leaves a pair that is already linked, and records the provenance the operator declared. A dry run lists what would be linked and changes nothing.

  Background:
    Given the site holds the Stories "story-a" and "story-b" and the References "ref-1" and "ref-2"
    And "story-a" cites "ref-2"

  Scenario: A dry run lists the links and writes none
    When an agent dry-runs linking "story-a" to "ref-1" as based_on and "story-b" to "ref-1" as based_on
    Then 2 links are listed as would be written
    And "story-a" is not linked to "ref-1"

  Scenario: The links are written and keep the existing cited link
    When an agent links "story-a" to "ref-1" as based_on and "story-b" to "ref-1" as based_on
    Then "story-a" is linked to "ref-1" as based_on
    And "story-b" is linked to "ref-1" as based_on
    And "story-a" still cites "ref-2"
    And the links record the agent's declared provenance

  Scenario: A pair that is already linked is left as it is
    Given "story-a" is based on "ref-1"
    When an agent links "story-a" to "ref-1" as cited and "story-b" to "ref-1" as based_on
    Then 1 link is written and 1 reported as already linked
    And "story-a" is still based_on "ref-1"

  Scenario Outline: One refused pair stops the whole run with nothing written
    When an agent links "story-b" to "ref-1" as based_on and <pair>
    Then the run is refused saying "<refusal>"
    And "story-b" is not linked to "ref-1"

    Examples:
      | pair                                         | refusal                    |
      | "story-missing" to "ref-1" as based_on       | No story found             |
      | "story-a" to "ref-missing" as based_on       | Reference not found        |
      | "story-a" to "ref-1" as aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa | short label                |

  Scenario: A run with no declared provenance is refused
    When an agent without declared provenance links "story-a" to "ref-1" as based_on
    Then the run is refused saying "PAPYRUS_PROVENANCE"
