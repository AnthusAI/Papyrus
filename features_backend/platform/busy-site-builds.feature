Feature: A page build that waits its turn is not a failure
  One build runs at a time on a site. On 2026-12-22 Threat Intelligence sent "a projection task failed for good" alarms all afternoon: 120 builds
  had found the site busy twice and were given up, though every one was queued and built minutes later. Most had no reason to run at all: each
  uploaded picture's record counted as a Story and asked for a draft preview.

  Scenario: A build that finds the site busy twice stays queued and raises no alarm
    Given a Story was published while another build held the site
    When its build finds the site busy, and so does the retry
    Then the retry is not a failure and the Story is still queued
    And the Story's pages are built once the site is free

  Scenario: A build the site is already making is not a failure
    Given a Story was published while another build held the site
    When its build finds the site busy making that same Story
    Then the task ends without a failure and the Story is not built twice

  Scenario Outline: A picture's record asks for no draft preview
    When a "<type>" record is saved
    Then no draft preview is asked for

    Examples:
      | type            |
      | image-round     |
      | image-candidate |
      | image-request   |
      | image-spend     |
      | image-file      |
