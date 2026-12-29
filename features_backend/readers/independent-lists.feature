Feature: A reader may hold any of a site's lists, the weekly and the daily together
  Every list a site offers is its own choice. A reader can be on the weekly newsletter and the daily summary at once, and on every new story as well, and turning one off leaves
  the others. Nothing chooses one for them: there are no choose-one groups of lists. Each list has its own audience, so a reader on both the weekly and the daily gets both
  issues. A periodic summary goes to the readers who are members when it goes out, so a reader who joined during the period gets the next summary. A reader who turns a list off gets no more of it. Nothing here is sent anywhere: the mailer is a recorder and every address is a placeholder.

  Background:
    Given a site with the lists "every-item", "daily" and "weekly"
    And the daily list is sent at "06:00" in "America/New_York"

  Scenario: A reader subscribes to the weekly and the daily together and gets both issues
    When the reader subscribes to "weekly" and "daily" together and confirms
    And the daily summary scheduled for "2026-11-06T06:00" local time is sent
    And the weekly issue scheduled for "2026-11-16T04:00" local time is sent
    Then the reader is on "daily" and "weekly" and nothing else
    And the reader has the daily summary scheduled for "2026-11-06T06:00" local time
    And the reader has the weekly issue scheduled for "2026-11-16T04:00" local time

  Scenario: A reader who joins one list and then the other holds both
    Given the reader has confirmed "weekly" on "2026-11-02T15:00:00Z"
    And the reader has confirmed "daily" on "2026-11-03T15:00:00Z"
    When the daily summary scheduled for "2026-11-06T06:00" local time is sent
    And the weekly issue scheduled for "2026-11-16T04:00" local time is sent
    Then the reader is on "daily" and "weekly" and nothing else
    And the reader has the daily summary scheduled for "2026-11-06T06:00" local time
    And the reader has the weekly issue scheduled for "2026-11-16T04:00" local time

  Scenario: Turning one list off leaves the other
    Given the reader has confirmed "weekly" on "2026-11-02T15:00:00Z"
    And the reader has confirmed "daily" on "2026-11-03T15:00:00Z"
    When the reader turns off "daily" on "2026-11-04T10:00:00Z"
    And the daily summary scheduled for "2026-11-06T06:00" local time is sent
    And the weekly issue scheduled for "2026-11-16T04:00" local time is sent
    Then the reader is on "weekly" and nothing else
    And the reader has the weekly issue scheduled for "2026-11-16T04:00" local time
    And the reader has no daily summary
    And the reader's membership of "weekly" began at "2026-11-02T15:00:00Z" and has no end

  Scenario: Every new story and the daily summary can be held together
    Given the reader has confirmed "every-item" on "2026-11-03T15:00:00Z"
    And the reader has confirmed "daily" on "2026-11-03T15:00:00Z"
    When the story "Morning story" is published and sent at "2026-11-04T14:00:00Z"
    And the daily summary scheduled for "2026-11-06T06:00" local time is sent
    Then the reader is on "daily" and "every-item" and nothing else
    And the reader has the message for "Morning story" once
    And the reader has the daily summary scheduled for "2026-11-06T06:00" local time

  Scenario: Turning the daily summary off stops it at once, even for a period the reader was in
    Given the reader has confirmed "daily" on "2026-11-03T15:00:00Z"
    And the reader has confirmed "weekly" on "2026-11-03T15:00:00Z"
    And the reader turns off "daily" on "2026-11-04T17:00:00Z"
    When the time is "2026-11-05T12:00:00Z"
    And the daily summary scheduled for "2026-11-05T06:00" local time is sent
    Then the reader has no daily summary
    And the reader is on "weekly" and nothing else

  Scenario: A reader who joins the daily summary during a period gets the summary that goes out next
    Given the reader has confirmed "weekly" on "2026-11-03T15:00:00Z"
    When the reader confirms "daily" on "2026-11-04T17:00:00Z"
    And the daily summary scheduled for "2026-11-05T06:00" local time is sent
    Then the reader has the daily summary scheduled for "2026-11-05T06:00" local time

  Scenario: The one-click unsubscribe from one message leaves only that list
    Given the reader has confirmed "every-item" on "2026-11-03T15:00:00Z"
    And the reader has confirmed "weekly" on "2026-11-03T15:00:00Z"
    And the story "Morning story" is published and sent at "2026-11-04T14:00:00Z"
    When the mail provider posts the one-click unsubscribe from the message for "Morning story"
    Then the reader is still on "weekly" and nothing else

  Scenario: Joining the daily summary again after leaving begins when the reader confirms it
    Given the reader has confirmed "daily" on "2026-11-03T15:00:00Z"
    And the reader has confirmed "weekly" on "2026-11-03T15:00:00Z"
    And the reader turns off "daily" on "2026-11-04T10:00:00Z"
    When the reader confirms "daily" on "2026-11-04T17:00:00Z"
    Then the reader's membership of "daily" begins at "2026-11-04T17:00:00Z"
    And the reader's membership of "weekly" began at "2026-11-03T15:00:00Z" and has no end

  Scenario: A stored list setting that still names a family is refused in words
    When a list settings document still names the family "digest" on a daily list
    Then the settings are refused saying lists are no longer grouped into families
