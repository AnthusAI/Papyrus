Feature: Published story history is scoped to its publication and version lineage
  Readers comparing an earlier publication can see the words and pictures that appeared
  together. The publisher retrieves each version from the story's own publication and withholds
  versions whose publication cannot be verified.

  Scenario: A legacy correction refers to mutable records without retained snapshots
    Given a published story with a cross-publication version reference in its correction
    When the CMS projection loads the story's public spime
    Then both unverified comparisons and their version labels are withheld
    And a withdrawn story no longer has a public spime

  Scenario: A reader opens an older image after its source has been replaced
    Given a story with a stored photo and an active spime rollout
    When the newsroom publishes its version and the source image bytes are replaced
    Then the published version's spime still renders the original photo from private storage

  Scenario: An older snapshot has an exact body but no verified publication number
    Given a legacy snapshot with an editorial number and a mutable copy of its story
    When the CMS prepares the older comparison from its retained bytes
    Then the original words are available without an editorial version label
