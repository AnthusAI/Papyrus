Feature: Editing a live story preserves the previous public version
  Editors can keep using Save in the newsroom. A live edit leaves the version that readers saw available for comparison.

  Scenario: The editor saves a change directly on the live article
    Given detailed history is active on a live article about the council
    When its signed-in editor saves new text from the newsroom
    Then the prior version still has its original text and the new version is public
    And its public revision has the signed-in editor's attribution
