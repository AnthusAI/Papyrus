Feature: Publishing makes a draft readable to guests and unpublishing takes it back
  Saving writes a draft that only the newsroom can read. Publishing copies it to the published record that guests read, and
  unpublishing removes that copy again. Publishing a second time with nothing changed does nothing, and a body that uses a
  directive Papyrus does not know cannot be saved, so it can never be published.

  Scenario: Publishing a draft makes it readable to guests
    Given an editor has saved an Article as a draft
    When the editor publishes it
    Then guests can read version 1 of the Article
    And the newsroom shows the Article as "published"

  Scenario: Unpublishing takes the Article back from guests
    Given an editor has saved an Article as a draft
    And the editor publishes it
    When the editor unpublishes it
    Then guests can no longer read the Article
    And the newsroom shows the Article as "draft"

  Scenario: Publishing again with nothing changed does nothing
    Given an editor has saved an Article as a draft
    And the editor publishes it
    When the editor publishes it again without changing it
    Then the publish says nothing changed
    And no records were written

  Scenario: A body with an unknown directive cannot be saved
    When an editor saves an Article whose body uses the unknown directive "nope"
    Then saving is refused with the code "markus-validation"
    And no records were written
