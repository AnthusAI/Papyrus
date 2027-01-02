@brand-agnostic
Feature: The newsroom has an Announcements page that lists every announcement and pauses them
  An editor who rates a Story five stars and sees Announce draft an X post must be able to find that announcement in the newsroom. The Announcements page is in the navigation
  beside Schedule. It lists every announcement newest first, one row for each Delivery: its channel, the Story it is about, where it stands as a mark and words, when it goes or
  went, and how it is reviewed. What is overdue comes first. Each row opens the Delivery's own page. The list is the read behind "papyrus announcements history list": indexed and a
  page at a time, with no subscription. Above the list, an admin pauses and resumes announcements and may say why; after a resume the page still says who paused and who resumed,
  when and why. These scenarios run on the local preview's seeded announcements: no real account, and nothing sends.

  Scenario: The Announcements page is in the navigation
    Given I open the Announcements page at 1440 by 1000
    Then the navigation has the entry "Announcements" and it is the current page

  Scenario: The list shows one row for each Delivery, newest first, with its words and mark
    Given I open the Announcements page at 1440 by 1000
    Then the Announcements page lists the Announcement "Story published" with 2 rows, one for each Delivery
    And the list names the Story "Published: harbor safety review"
    And in the "Story published" Announcement the "X" row reads "Dry run: not sent" with an icon
    And in the "Story published" Announcement the "Email" row reads "Sent" with an icon

  Scenario: What is overdue comes first and says so
    Given I open the Announcements page at 1440 by 1000
    Then the Announcements page shows an Overdue section before the Announcements
    And the Overdue section has a row that says "Overdue" with an icon

  Scenario: A row opens the Delivery's own page
    Given I open the Announcements page at 1440 by 1000
    Then a row offers "Open the draft" and it goes to the Delivery's page under "/newsroom/announcements/"

  Scenario: Pausing says why and resuming keeps who and when
    Given I open the Announcements page at 1440 by 1000
    When I pause announcements on the Announcements page saying "Checking the X drafts"
    Then the Announcements page pause text says "paused by hand" and "Checking the X drafts" is kept
    When I resume announcements on the Announcements page saying "Drafts look right"
    Then the Announcements page shows "Posts follow the mode below."
    And the Announcements page says "Last paused by demo"
    And the Announcements page says "Last resumed by demo"
    And the Announcements page says "Drafts look right"

  Scenario: Every attempt keeps its time and the provider's message, with the cost and the checks passed
    Given I open the Announcements page at 1440 by 1000
    Then a Delivery line should list 3 attempts, each with its time
    And attempt 1 of that line should quote the provider's message "rate limit: try again in 1 hour"
    And attempt 2 of that line should quote the provider's message "X refused the post: duplicate content"
    And that line should show its cost "Cost $0.20" with an icon
    And that line should list the checks it passed "Fits X"
    And that line should list the checks it passed "Every claim is in the Story"
    And that line should say "Announced on X by @handle_demo" with the time and a link to the post

  Scenario: The page leads to the announcement settings, outside the list
    Given I open the Announcements page at 1440 by 1000
    Then the Announcements page links to the announcement settings at "/administration/announcements", outside the list
