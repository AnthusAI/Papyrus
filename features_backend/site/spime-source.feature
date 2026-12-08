Feature: Published story history is scoped to its publication and version lineage
  Readers comparing an earlier publication can see the words and pictures that appeared
  together. The publisher retrieves each version from the story's own publication and withholds
  versions whose publication cannot be verified.

  Scenario: A correction references a version belonging to another tenant
    Given a published story with a cross-publication version reference in its correction
    When the CMS projection loads the story's public spime
    Then the corrected version is available and the other publication's draft is withheld
    And a withdrawn story no longer has a public spime

  Scenario: A reader opens an older image after its source has been replaced
    Given a story with a stored photo and an active spime rollout
    When the newsroom publishes its version and the source image bytes are replaced
    Then the published version's spime still renders the original photo from private storage
