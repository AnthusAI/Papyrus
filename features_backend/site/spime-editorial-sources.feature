Feature: A private story timeline follows its committed newsroom records
  Editors can look up a story’s notes, reviews and associations in one history. A link changes
  public dates only when both stories were public when the link changed.

  Scenario: Source redelivery keeps human notes, agent notes and a review decision distinct
    Given committed notes, an approval and a second tenant's records on the newsroom streams
    When the site's change feed receives the same batch twice
    Then private history points to each note and decision once and omits their text

  Scenario: Related stories and image and tag changes keep their source and both sides of changes
    Given a related story link, its removal and reinstatement, and a tag and picture replacement
    When the site's change feed receives the same batch twice
    Then both stories keep all link transitions and the tagged story keeps its changed metadata

  Scenario Outline: A related story changes the public date only when both pages were public
    Given a publication ledger and a published town budget story
    And its related story was <status> at the instant the two were linked
    When the trusted relation stream delivers the same symmetric link twice
    Then both activity partitions keep one <visibility> link change with the original date
    Examples:
      | status          | visibility |
      | published       | public     |
      | still a draft   | private    |
      | withdrawn       | private    |

  Scenario Outline: A cleared source link can change a published story's public details
    Given a publication ledger and a published town budget story
    And its related story was published at the instant the two were linked
    And the related external source has <status> curation
    When the trusted relation stream delivers the same symmetric link twice
    Then only the story partition keeps one <visibility> source change
    Examples:
      | status   | visibility |
      | accepted | public     |
      | pending  | private    |
