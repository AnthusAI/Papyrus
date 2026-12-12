Feature: A roundup issue is an Announcement and an email Delivery from its draft to its archive page
  A weekly roundup is made, approved, sent and archived as an Announcement and one email Delivery, and nothing else. The Announcement is the decision to send the week's issue, with
  the list and the week as its once-only key; the Delivery holds the issue's words as a file in S3, who approved it and for what time, the fan-out counts and the address of the archive
  page. The newsletter table keeps only what is about the readers: who was mailed and the counters of the send. An editor sees the issue as a draft, scheduled, sending or sent, and an
  edit after the approval takes it back to waiting for approval.

  Background:
    Given a site with a weekly roundup and 3 confirmed subscribers
    And the week's published items have been drafted into an issue

  Scenario: The draft is an Announcement for the list and the week, with one email Delivery that waits for approval
    Then the Announcement "roundup:weekly:2027-W02" exists and announces 1 Story
    And the issue is the one email Delivery of that Announcement, for the list "weekly", waiting for a hard approval
    And the issue is "draft"

  Scenario: A second run for the same week finds the same issue
    When the schedule drafts the roundup again
    Then the roundup catalog holds 1 Announcement and 1 Delivery
    And the second draft names the same issue

  Scenario: The words are a file and the catalog row holds only their key and hash
    Then the issue's words begin with its subject as a heading
    And the issue's catalog row holds the key and hash of its words and no text

  Scenario: Approval, its time and its approver are on the Delivery
    When an admin approves the issue for an hour from now
    Then the issue is "scheduled"
    And the Delivery is approved by "admin-user" for its newest version and goes an hour from now
    And a one-time schedule is set for the issue

  Scenario: Editing the words after the approval takes the approval back
    Given an admin approves the issue for an hour from now
    When an editor changes the issue body
    Then the issue is "draft"
    And the issue note says "edited after approval; approve again"

  Scenario: Sending opens one attempt and the fan-out counts are the Delivery's
    Given an admin approves the issue for an hour from now
    When the schedule fires the send for the issue
    And the worker handles the queued messages
    Then the Delivery has one attempt, which is sent
    And the Delivery counts 3 queued and 3 sent
    And the issue is "sent"

  Scenario: The archive page is the Delivery's result address
    Given an admin approves the issue for an hour from now
    When the schedule fires the send for the issue
    And the worker handles the queued messages
    Then the issue is published to the archive once
    And the Delivery's result address is the archive page
    And the Announcement is released

  Scenario: The newsletter table keeps the readers' send ledger and counters and no issue row
    Given an admin approves the issue for an hour from now
    When the schedule fires the send for the issue
    And the worker handles the queued messages
    Then the newsletter table holds only the issue's counters and one send row for each reader
    And no row of the newsletter table holds the issue's subject, status, approval or words

  Scenario: A site that was paused resumes without mailing anyone twice
    Given an admin approves the issue for an hour from now
    When the schedule fires the send for the issue
    And one message is handled and then the site is paused
    Then the issue is "blocked"
    When the site is resumed and an admin approves the issue again
    And the schedule fires the send for the issue
    And the worker handles the queued messages
    Then 3 emails are sent, each to a different subscriber
    And the Delivery has 2 attempts, the first refused and the second sent
