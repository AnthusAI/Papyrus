@checklist-gate
Feature: A story enters the reader's history with its first publication
  A bench reporter revises the measured temperature, changes the byline and uploads two charts.
  Editors can trace every save and upload, while readers see only changes that went live. The bench notebook (an agent) publishes
  its revisions of the live story only after an editor approves each one (live-story-change-approval.feature).

  Scenario: Follow one story from a fresh draft to a revised chart
    Given the newsroom captures its calibration article from the first draft forward
    Then its paginated staff history identifies the seven drafts and both chart uploads
    And its reader timeline dates only the six publications
    And the comparisons show the published text, byline, figure replacement and caption
    And a second local run reproduces the captured history and image bytes
