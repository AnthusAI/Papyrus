Feature: A Story whose announce run failed is announced again while it is still news, and a machine never sends an old post
  When the announce agent's run for a Story fails, nothing is announced and the wake is spent. The daily hygiene sweep sends the failed run's wake again, once, if the run began
  within the last 48 hours and the Story still has no Announcement, a few Stories at a time. The run that follows decides as every run does, so the star rule, the budget and the
  checks all stand. A post whose link check blocked it and that was drafted more than 48 hours ago is not sent by a wake or a recheck: it waits for a person to resume it.

  Scenario: A Story whose announce run failed an hour ago is woken again once
    Given the announce agent's run for a Story failed an hour ago and the Story has no Announcement
    When the hygiene sweep recovers failed announce runs
    Then the Story's wake is sent again under a key of its own and the failed run is off the attention list

  Scenario: A failed run more than 48 hours old is left for a person
    Given the announce agent's run for a Story failed 49 hours ago and the Story has no Announcement
    When the hygiene sweep recovers failed announce runs
    Then no wake is sent again for the Story

  Scenario: Only a few Stories are woken in one sweep, newest first
    Given the announce agent's runs for 5 Stories failed in the last day
    When the hygiene sweep recovers failed announce runs
    Then 3 wakes are sent for the 3 newest Stories

  Scenario: A post whose link check blocked it nine days ago is not checked again by a wake
    Given an X post drafted 9 days ago and blocked by its link check
    When the Story wakes the announce agent
    Then the post stays blocked and the run says it is left alone for a person to resume

  Scenario: The sweep does not wake an old post that nobody released, or an old issue
    Given an overdue X post drafted 15 days ago that no person released and an overdue X post drafted an hour ago
    When the hygiene sweep wakes overdue records again
    Then only the recent post's wake is sent and both get their flag
