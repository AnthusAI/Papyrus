Feature: Pages are rebuilt, brought up to date and inspected on the caller's own sign-in
  The three page commands of work item B03 run from the command line and the hosted tools through the site's own refreshSitePages mutation, with no AWS call. The site keeps
  the cap on paths and the dry run; an agent may not ask to go over the cap, and inspecting a page changes nothing.

  Scenario: Inspecting a page answers the same on both surfaces and only reads
    Given a B03 site whose page is current
    When a B03 editor inspects the Story "story-1" from the command line and from the hosted tools
    Then both B03 answers are the same and start with "EVERYTHING CURRENT"
    And no B03 request asked for a repair

  Scenario: An editor brings a Story's live page up to date
    Given a B03 site whose page is current
    When a B03 editor updates the Story "story-1" live from the hosted tools
    Then the B03 site was asked once for "site_update_live"
    And the B03 audit record names "ed@example.test"

  Scenario: An agent may not go over the cap on paths
    Given a B03 site whose page is current
    When a B03 agent updates the Story "story-1" live forcing 40 paths
    Then the B03 call is refused mentioning "--force-paths from an agent"
    And the B03 site was not asked anything

  Scenario: Rebuilding pages is for admins
    Given a B03 site whose page is current
    When a B03 editor rebuilds the pages of the Story "story-1" from the hosted tools
    Then the B03 call is refused mentioning "admin group"
    And the B03 site was not asked anything

  Scenario: The hosted tools start a rebuild and say how to see its end
    Given a B03 site that schedules a rebuild as a job
    When a B03 admin rebuilds the pages of the Story "story-1" from the hosted tools
    Then the B03 site was asked once for "site_rerender_pages"
    And the B03 answer names the command "papyrus system pages rerender --story story-1 --status"
