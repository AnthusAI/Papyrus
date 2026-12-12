Feature: The Announcements page lets the site owner connect X and decide what is announced
  Under Administration, an admin follows a plain setup guide, enters the keys of their own X developer app, connects the
  site's X account, sets the mode, the rules and the budget, and sees what would be posted. The demo workspace uses fixture
  data and never contacts X.

  @brand-agnostic
  Scenario: The page explains the setup in plain words
    Given I open the announcements page at 1440 by 1000
    Then the announcements page should show the section "Set up your X account"
    And the setup guide should say a paid X subscription does not include API access
    And the setup guide should list 6 steps
    And the callback address should end with "/settings/announcements/x/callback" and have a Copy button

  @brand-agnostic
  Scenario: Entering the keys shows the client ID and never the secret
    Given I open the announcements page at 1440 by 1000
    When I enter the client ID "client-123" and the client secret "s3cret-value" and save the keys
    Then the page should say "Secret saved"
    And the text "s3cret-value" should not appear anywhere on the page

  @brand-agnostic
  Scenario: Connecting the account shows its handle, permissions and refresh health
    Given I open the announcements page at 1440 by 1000
    When I enter the client ID "client-123" and the client secret "s3cret-value" and save the keys
    And I choose Connect X account
    Then the connection should read "Connected: @mom_test"
    And the permissions should include "tweet.write" and "offline.access"
    And the refresh health should read "Healthy"

  @brand-agnostic
  Scenario: Disconnecting pauses announcements and says why
    Given I open the announcements page at 1440 by 1000
    When I enter the client ID "client-123" and the client secret "s3cret-value" and save the keys
    And I choose Connect X account
    And I choose Disconnect
    Then the connection should read "No X account connected"
    And the pause text should say "the X account is not connected"

  @brand-agnostic
  Scenario: Everything is off by default and a mode that needs an account says so
    Given I open the announcements page at 1440 by 1000
    Then the mode "Off" should be selected
    When I choose the mode "Dry run"
    Then the page should list the blocker "Connect an X account first."

  @brand-agnostic
  Scenario: The minimum rating is never offered below the three-star floor
    Given I open the announcements page at 1440 by 1000
    Then the minimum rating choices should be "3 stars, 4 stars, 5 stars"
    And "5 stars" should be selected with the word Selected

  @brand-agnostic
  Scenario: The owner adds a rule for Posts at 4 stars and saves
    Given I open the announcements page at 1440 by 1000
    Then the page should show 1 rule
    When I add a rule
    And in rule 2 I choose Story types "Posts" only and "4 stars"
    And I save the settings
    Then the page should say "Saved."
    And the page should show 2 rules
    And rule 2 should read "Posts, 4 stars or more"

  @brand-agnostic
  Scenario: The owner removes a rule
    Given I open the announcements page at 1440 by 1000
    When I add a rule
    And in rule 2 I choose Story types "Posts" only and "4 stars"
    And I save the settings
    And I remove rule 2
    And I save the settings
    Then the page should show 1 rule
    And rule 1 should read "Articles, 5 stars"

  @brand-agnostic
  Scenario: A new rule shows that it takes effect when saved, a saved rule shows its date
    Given I open the announcements page at 1440 by 1000
    Then rule 1 should say "In effect since 12 Nov 00:00 UTC"
    When I add a rule
    Then rule 2 should say "Takes effect when you save"
    When in rule 2 I choose Story types "Posts" only and "4 stars"
    And I save the settings
    Then rule 2 should say "In effect since"
    And rule 1 should say "In effect since 12 Nov 00:00 UTC"

  @brand-agnostic
  Scenario: A rule with no Story types is refused with a clear sentence
    Given I open the announcements page at 1440 by 1000
    When I add a rule
    And in rule 2 I turn off the Story type "Articles"
    And I save the settings
    Then the page should say "Rule 2 has no Story types. Choose Articles, Posts or both."

  @brand-agnostic
  Scenario: With no rules a mode that announces says a rule is needed
    Given I open the announcements page at 1440 by 1000
    When I remove rule 1
    And I choose the mode "Dry run"
    Then the page should say "Add at least one rule before choosing Dry run or On."

  @brand-agnostic
  Scenario: Pausing shows who and why, and resuming clears it
    Given I open the announcements page at 1440 by 1000
    When I choose Pause announcements
    Then the pause text should say "paused by hand"
    When I choose Resume announcements
    Then the pause text should say "Posts follow the mode below."

  @brand-agnostic
  Scenario: A budget is a plain number, saved with the settings
    Given I open the announcements page at 1440 by 1000
    When I enter the budget 10 and save the settings
    Then the page should say "Saved."
    And the budget field should read "10"

  @brand-agnostic
  Scenario: An admin chooses how X story posts are reviewed, in words, and sees the current choice
    Given I open the announcements page at 1440 by 1000
    Then the announcements page should show the section "Review and timing"
    And the review choices should be "A person approves each post, Posts on schedule unless someone steps in, Posts right away"
    And the review "A person approves each post" should be selected with the word Selected
    And the current review should say "A person approves each post"
    When I choose the review "Posts on schedule unless someone steps in" and save the review and timing
    Then the page should say "X story posts: Posts on schedule unless someone steps in."
    And the current review should say "Posts on schedule unless someone steps in"

  @brand-agnostic
  Scenario: Posts right away is refused while the floor stands, and the page says so in words
    Given I open the announcements page at 1440 by 1000
    When I choose the review "Posts right away" and save the review and timing
    Then the page should say "The review was not saved."
    And the current review should say "A person approves each post"

  @brand-agnostic
  Scenario: An admin sets how long after drafting X story posts go, and the lock before it
    Given I open the announcements page at 1440 by 1000
    When I set X story posts to post 60 minutes after the draft with a 5 minute lock and save the review and timing
    Then the page should say "X story posts go 60 minutes after the draft, locked 5 minutes before."
    And the timing explanation should say "a soft post goes out unless someone has stopped it"
    And the timing fields should read 60 and 5

  @brand-agnostic
  Scenario: A lock longer than the wait is refused before anything is saved
    Given I open the announcements page at 1440 by 1000
    When I set X story posts to post 10 minutes after the draft with a 15 minute lock
    Then the timing problem should say "more than the 10 minutes after the draft"
    And the review and timing save button should be disabled

  @brand-agnostic
  Scenario: The review and timing card fits an iPad and a phone
    Given I open the announcements page at 820 by 1180
    Then the announcements page should not scroll sideways
    And the timing fields should be visible
    Given I open the announcements page at 375 by 812
    Then the announcements page should not scroll sideways
    And the timing fields should be visible

  @brand-agnostic
  Scenario: The price table shows the date it was copied
    Given I open the announcements page at 1440 by 1000
    Then the price table should say "as of 12 Nov 2026"

  @brand-agnostic
  Scenario: The list shows one line for each Delivery under one Announcement
    Given I open the announcements page at 1440 by 1000
    Then the "Story published" announcement about "harbor safety review" should have 2 lines, one for each Delivery
    And in it the "Email" line should read "Sent" with an icon
    And in it the "X" line should read "Dry run: not sent" with an icon

  @brand-agnostic
  Scenario: Each Delivery says how it is reviewed, in words and a mark
    Given I open the announcements page at 1440 by 1000
    Then the "Story published" announcement about "harbor safety review" should have 2 lines, one for each Delivery
    And in it the "Email" line should show the review "Released by a person" with an icon
    And the "Correction" announcement about "harbor safety review" should have 1 line, one for each Delivery
    And in it the "X" line should show the review "Released automatically by publication policy" with an icon
    And the "Story published" announcement about "lighthouse keepers" should have 2 lines, one for each Delivery
    And in it the "Email" line should show the review "Goes at its lock time unless a person stops it" with an icon
    And the "Roundup" announcement about "lighthouse keepers" should have 1 line, one for each Delivery
    And in it the "Email" line should show the review "Waits for a person to release it" with an icon

  @brand-agnostic
  Scenario: A due Delivery with no attempt says Overdue
    Given I open the announcements page at 1440 by 1000
    Then the "Story published" announcement about "lighthouse keepers" should have 2 lines, one for each Delivery
    And in it the "X" line should say "Overdue" with an icon
    And the overdue section should hold an "X" line

  @brand-agnostic
  Scenario: A Delivery with an attempt that has no answer says Outcome unknown
    Given I open the announcements page at 1440 by 1000
    Then the "Correction" announcement about "harbor safety review" should have 1 line, one for each Delivery
    And in it the "X" line should say "Outcome unknown" with an icon
    And the page should say that a Delivery has an attempt with no answer yet

  @brand-agnostic
  Scenario: A blocked draft shows its review flag once for its Announcement
    Given I open the announcements page at 1440 by 1000
    Then the "Story published" announcement about "lighthouse keepers" should have 2 lines, one for each Delivery
    And in it the "Email" line should read "Blocked: check failed" with an icon
    And the announcement should show the review flag once

  @brand-agnostic
  Scenario: Nothing on the list depends on colour or borders
    Given I open the announcements page at 1440 by 1000
    Then every state on the list should be an icon together with words
    And nothing on the list should have a border

  @brand-agnostic
  Scenario: The page fits a phone
    Given I open the announcements page at 375 by 812
    Then the announcements page should not scroll sideways
