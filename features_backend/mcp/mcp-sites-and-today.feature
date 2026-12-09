Feature: Agents ask which site they are on and what needs a person today
  The papyrus tool answers "sites list" and "today" on a site with MCP. A hosted server serves one site, so the list holds that
  site and the caller's role on it. Neither has a tool of its own: they are words of the papyrus grammar, like every command.

  Scenario: sites list on a dedicated server shows its one site and the caller's role
    Given an editor connected to a site with MCP
    And the editor's sign-in carries the group "editor"
    When the editor runs "sites list" on papyrus
    Then the answer lists one site with the domain "news.example" and the role "editor"

  Scenario: A --site naming another site is refused
    Given an editor connected to a site with MCP
    When the editor runs "sites list --site other.example" on papyrus
    Then the answer is the error "unknown_site"

  Scenario: today runs through the read tool
    Given an editor connected to a site with MCP
    And the site answers Today with one responsibility that ran
    When the editor runs "today --runs" on papyrus
    Then the answer is Today for the day "2026-12-07" with its runs listed
    And the same command without --runs leaves the runs out

  Scenario: Today shows the first page of what needs attention and says how to read the rest
    Given an editor connected to a site with MCP
    And the site's Today has 25 items that need attention
    When the editor runs "today" on papyrus
    Then Today lists 10 items that need attention and says there are 25
    And Today gives the token for the next page
    And the next page, read with that token and a limit of 20, lists the last 15 and gives no token

  Scenario: The only tools are papyrus and papyrus_write
    Given an editor connected to a site with MCP
    When the editor lists the tools the site offers
    Then the only tools are papyrus and papyrus_write
    And asking for sites_list by name is refused
