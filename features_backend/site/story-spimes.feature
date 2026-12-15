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
    Then the compact history identifies the correction and omits the expanded comparison

  Scenario: A private change after publication cannot advance the reader's date
    Given an existing article whose project cost was corrected after history rollout
    And the correction has never been published
    When its publisher projects the detailed history and updated date on the article
    Then only original publication is visible and there is no updated date

  Scenario: An update on the day of first publication shows no updated date
    Given an existing article whose project cost was corrected after history rollout
    And the article was first published earlier on the day of its correction
    When its publisher projects the detailed history and updated date on the article
    Then the dated correction identifies the affected version and its autonomous AI editor
    And the page shows no updated date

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

  Scenario: A night edition changes only its cover illustration
    Given an existing article whose project cost was corrected after history rollout
    And only the night variant of the published cover has changed
    When its publisher projects the detailed history and updated date on the article
    Then both versions retain their night cover and the same day illustration
    And the collapsed update is labeled "Headline image updated"

  Scenario: A headline image comparison shows its public credit and authorized approval
    Given an existing article whose project cost was corrected after history rollout
    And the published cover changes with public credit and approval
    When its publisher projects the detailed history and updated date on the article
    Then the cover comparison shows its public evidence without exposing newsroom approval

  Scenario: Suppression removes the headline image and its public attribution
    Given an existing article whose project cost was corrected after history rollout
    And the published cover changes with public credit and approval
    And the retained headline image has been withheld
    When its publisher projects the detailed history and updated date on the article
    Then the public history omits the withheld image credit and approval

  Scenario: A revision changes a body illustration
    Given an existing article whose project cost was corrected after history rollout
    When its publisher projects the detailed history and updated date on the article
    Then the collapsed update is labeled "Image updated"

  Scenario: A revision replaces the headline image at the same address
    Given an existing article whose project cost was corrected after history rollout
    And the published cover has new retained bytes at the same address
    When its publisher projects the detailed history and updated date on the article
    Then the collapsed update is labeled "Headline image updated"
    And the expanded update identifies the recorded uploader separately

  Scenario: Later versions reuse an earlier confidential paragraph with different emphasis
    Given an existing article whose project cost was corrected after history rollout
    And a later snapshot repeats a paragraph removed by the suppression decision
    When its publisher projects the detailed history and updated date on the article
    Then the later comparison also withholds that paragraph

  Scenario: One public item identifier refers to different immutable publication snapshots
    Given an existing article whose project cost was corrected after history rollout
    And the two snapshots share an item identifier and a person published an AI edit
    When its publisher projects the detailed history and updated date on the article
    Then the comparison reads both exact snapshots and credits publication and editing separately

  Scenario: A table is typeset differently without changing any of its words
    Given an existing article whose project cost was corrected after history rollout
    And the editor only changes the table's number column from left to right alignment
    When its publisher projects the detailed history and updated date on the article
    Then opening the comparison shows the same figures aligned differently in the two versions

  Scenario: A public event refreshes an existing page and its history stylesheet without saving another story version
    Given an opted-in published story initially has no history available
    When a public history event queues the same item for projection
    Then the article gets its dated entry and content-versioned history stylesheet
    And the next build picks up a changed history stylesheet without a story edit

  Scenario: An exact comparison has an unnumbered earlier publication
    Given an existing article whose project cost was corrected after history rollout
    And the old publication's snapshot has no verified public version number
    When its publisher projects the detailed history and updated date on the article
    Then the reader sees the earlier words under an unnumbered Before heading

  Scenario Outline: A template sets the initial story history disclosure
    Given an existing article whose project cost was corrected after history rollout
    When its publisher sets the "<mode>" history include expanded to "<expanded>"
    Then the history panel starts "<state>" and the correction starts collapsed

    Examples:
      | mode     | expanded | state     |
      | detailed | false    | collapsed |
      | summary  | true     | expanded  |

  Scenario: History details are served separately from the crawlable story
    Given an existing article whose project cost was corrected after history rollout
    When its publisher projects the detailed history and updated date on the article
    Then the article sends only the history control and the current story
    And the history delivers a small timeline and separately requested comparisons
    And the dedicated history path is excluded for general and named search crawlers

  Scenario Outline: A projected comparison is removed after suppression
    Given an opted-in published story initially has no history available
    And a public comparison has been served from its own URL
    When the editor withholds the comparison and the publisher refreshes "<scope>"
    Then the dated entry remains and its previous comparison URL is gone

    Examples:
      | scope          |
      | the story      |
      | all item pages |
      | the whole site |
