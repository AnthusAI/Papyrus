Feature: Sent roundup issues are converted once into Announcements and Deliveries, and nothing about a reader is touched
  A roundup used to be a row in the newsletter table: the issue, its rendered mail, and one claim for each list and week. A roundup is now an Announcement, whose once-only key is
  the list and its period, and one email Delivery. A command converts the issues that were sent: the period row becomes the once-only key, so the weekly run finds the week done and
  makes nothing; the issue's send time, who approved it and when, its counts and its archive address move to the records; its words and its rendered mail go to S3 and none of them is
  on a catalog row. Sends are frozen for the window, so the command refuses while an issue is being sent. It only reads the newsletter table: every reader's send row, suppression
  row and consent evidence stay exactly where they were. Counts are checked against the issue's own before sends resume. Running it twice changes nothing. Nothing here sends a mail or reaches a
  real table: the newsletter table is a stand-in that refuses every write, and every address is a placeholder.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-11-30T12:00:00Z"
    And a newsletter table with the weekly list "weekly"

  Scenario: A sent issue becomes an Announcement and a sent email Delivery that keep its dates, counts, approver and archive address
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    When the sent issues are converted
    Then the Announcement "roundup:weekly:2026-W46" exists and went at "2026-11-17T09:00:00Z"
    And the email Delivery of "roundup:weekly:2026-W46" is sent to the list "weekly" with the approver "ada" at "2026-11-16T15:00:00Z"
    And the email Delivery of "roundup:weekly:2026-W46" keeps the archive address "https://machines.example/roundups/issue-46.html"
    And the email Delivery of "roundup:weekly:2026-W46" has one attempt, which names the conversion

  Scenario: The period row becomes the once-only key, and a manual issue gets a key of its own
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    And the manual issue "issue-m1" of "weekly" was sent with 20 sent
    When the sent issues are converted
    Then the Announcement "roundup:weekly:2026-W46" exists and went at "2026-11-17T09:00:00Z"
    And the Announcement "roundup:weekly:issue-issue-m1" exists and went at "2026-11-17T09:00:00Z"
    And the catalog holds 2 Announcements and 2 Deliveries

  Scenario: Running the command twice changes nothing
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    When the sent issues are converted
    And the sent issues are converted again
    Then the second run made 0 Announcements and changed no Delivery
    And the catalog holds 1 Announcement and 1 Delivery
    And the email Delivery of "roundup:weekly:2026-W46" has one attempt, which names the conversion

  Scenario: The fan-out counts are the issue's, and the check says so
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    When the sent issues are converted
    Then the email Delivery of "roundup:weekly:2026-W46" counts 412 sent, 3 failed and 9 suppressed
    When the converted issues are checked
    Then the run said "1 sent issues and 0 drafts match their Deliveries."
    And the run exited with 0

  Scenario: A difference in the counts is named by the check
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    And the sent issues are converted
    When the Delivery of "roundup:weekly:2026-W46" is changed to count 400 sent
    And the converted issues are checked
    Then the check names the issue "issue-46" and says its counts differ
    And the run exited with 1

  Scenario: The words and the rendered mail are in S3 and never in the catalog
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    When the sent issues are converted
    Then the words of the email Delivery of "roundup:weekly:2026-W46" are in S3, with the rendered mail kept beside them
    And no catalog row holds the words, the HTML or the text of the issue

  Scenario: Nothing about a reader is touched
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    When the sent issues are converted
    Then the newsletter table is exactly as it was, and nothing was written to it
    And every reader's send row, suppression row and consent evidence is still in the table

  Scenario: Sends must be frozen: the command refuses while an issue is being sent and writes nothing
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    And the issue "issue-47" of "weekly" is scheduled
    When the sent issues are converted
    Then the run said "Sends are not frozen: issue-47 (weekly) is scheduled"
    And the run exited with 1
    And the catalog holds no Announcement

  Scenario: Issues that did not finish are listed and left as they are
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    And the issue "issue-47" of "weekly" is stopped
    When the conversion is planned
    Then the run said "1 sent issues and 0 drafts to convert, 0 in flight, 1 left as they are."
    And the run said "left issue-47: weekly is stopped"
    And the catalog holds no Announcement

  Scenario: A draft that never went becomes a ready email Delivery that waits for approval, under the week's key
    Given the issue "issue-47" of "weekly" for the old period "2026-47" is a draft
    When the sent issues are converted
    Then the Announcement "roundup:weekly:2026-W47" exists and announces the issue Story
    And the email Delivery of "roundup:weekly:2026-W47" is a draft for the list "weekly" that no one has approved
    And the words of the draft "roundup:weekly:2026-W47" are the issue Story's title as a heading and its body
    And the run said "1 drafts"

  Scenario: An approval the old row held is not carried over
    Given the issue "issue-47" of "weekly" for the old period "2026-47" is blocked
    When the sent issues are converted
    Then the email Delivery of "roundup:weekly:2026-W47" is a draft for the list "weekly" that no one has approved

  Scenario: Converting the drafts twice changes nothing, and the check says they match
    Given the issue "issue-47" of "weekly" for the old period "2026-47" is a draft
    When the sent issues are converted
    And the sent issues are converted again
    Then the roundup conversion catalog holds 1 Announcement and 1 Delivery
    And the second run made 0 Announcements and changed no Delivery
    When the converted issues are checked
    Then the run said "0 sent issues and 1 drafts match their Deliveries."
    And the run exited with 0

  Scenario: A draft is listed by the plan and nothing is written
    Given the issue "issue-47" of "weekly" for the old period "2026-47" is a draft
    When the conversion is planned
    Then the run said "convert draft issue-47: roundup:weekly:2026-W47"
    And the catalog holds no Announcement

  Scenario: A dry run reads and prints only
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    When the conversion is run as a dry run
    Then the run said "convert issue-46: roundup:weekly:2026-W46"
    And nothing was written to the catalog
    And the newsletter table is exactly as it was, and nothing was written to it

  Scenario: Writing needs the freeze to be declared
    Given the issue "issue-46" of "weekly" for the old period "2026-46" was sent with 412 sent, 3 failed and 9 suppressed
    When the sent issues are converted without saying the sends are frozen
    Then the command was refused for want of --sends-frozen
    And the catalog holds no Announcement
