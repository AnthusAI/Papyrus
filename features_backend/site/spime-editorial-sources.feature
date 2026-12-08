Feature: A private story timeline follows its committed newsroom records
  Editors can look up a story’s notes, reviews and associations in one history. A link changes
  public dates only when both stories were public when the link changed.

  Scenario: Source redelivery keeps human notes, agent notes and a review decision distinct
    Given committed notes, an approval and a second tenant's records on the newsroom streams
    When the site's change feed receives the same batch twice
    Then private history points to each note and decision once and omits their text

  Scenario: The private record of tag and image changes keeps their previous and next values
    Given a tag and picture replacement on the same story
    When the site's change feed receives the same batch twice
    Then the tagged story keeps its changed metadata once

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

  Scenario: Two published stories keep real changes when an editor removes and reinstates their link
    Given a publication ledger and a published town budget story
    And its related story was published at the instant the two were linked
    And the link was later removed and reinstated
    When the trusted relation stream delivers the same symmetric link twice
    Then both stories preserve all three public changes in their own partitions

  Scenario Outline: Shared history keeps a removed tag and picture when the parent version disappears first
    Given a publication ledger and a published town budget story
    When its shared backend receives the parent deletion <order> the tag and image
    Then the original tenant keeps exactly one tag change and one picture change
    And a different tenant and a tenantless legacy row cannot claim those changes
    Examples:
      | order  |
      | before |
      | after  |

  Scenario: The shared handler resolves a note only inside its publication's story thread
    Given a publication ledger and a published town budget story
    When a shared editor posts one note in their own thread and another names a foreign thread
    Then the owned story keeps just the note posted in its thread

  Scenario: A tenantless review on a dedicated backend needs an Item in the site's tenant
    Given a publication ledger and a published town budget story
    When a dedicated feed receives legacy review requests about an owned and a foreign lineage
    Then the owned story keeps just its private review request
