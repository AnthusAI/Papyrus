Feature: A reader can inspect a story's public provenance
  Readers following a correction can see when it was published, which version it affected, who
  made the change and how the published words and pictures changed. An editor can protect
  confidential material while keeping the correction on record.

  Scenario: A reader follows a dated correction and sees the two published versions
    Given an existing article whose project cost was corrected after history rollout
    When its publisher projects the detailed history and updated date on the article
    Then the dated correction identifies the affected version and its autonomous AI editor
    And the reader can compare the typeset words and the two retained pictures
    And the private rating, draft and note stay out of the public page and its update date

  Scenario: A confidential paragraph and picture are withdrawn from comparisons
    Given an existing article whose project cost was corrected after history rollout
    And the editor has suppressed the older version and its picture
    When its publisher projects the detailed history and updated date on the article
    Then the dated correction is still reachable and the old wording and image are absent

  Scenario: A publication opts into the compact history in its Markus story layout
    Given an existing article whose project cost was corrected after history rollout
    When its publisher projects the summary include in its Markus story layout
    Then the compact history links to the correction and omits the expanded comparison

  Scenario: A private change after publication cannot advance the reader's date
    Given an existing article whose project cost was corrected after history rollout
    And the correction has never been published
    When its publisher projects the detailed history and updated date on the article
    Then only original publication is visible and there is no updated date

  Scenario: The editor withdraws one picture reused under a different filename
    Given an existing article whose project cost was corrected after history rollout
    And the editor has withdrawn only the old picture by its retained identity
    When its publisher projects the detailed history and updated date on the article
    Then the dated correction is still reachable and all appearances of the withdrawn picture are withheld

  Scenario: A provider's historical picture disappears and the old source address now serves something else
    Given an existing article whose project cost was corrected after history rollout
    And the historical cover has no retained rendition
    When its publisher projects the detailed history and updated date on the article
    Then the comparison identifies the unavailable image and does not request the live URL
