Feature: Agents ask which site they are on and what needs a person today
  The papyrus tool answers "sites list" and "today" on a site that turns the unified tools on. A hosted server serves one site, so the list holds that
  site and the caller's role on it. Neither command is a named tool: they exist only as words of the papyrus grammar.

  Scenario: sites list on a dedicated server shows its one site and the caller's role
    Given an editor connected to a site that has turned on the unified tools
    And the editor's sign-in carries the group "editor"
    When the editor runs "sites list" on papyrus
    Then the answer lists one site with the domain "news.example" and the role "editor"

  Scenario: A --site naming another site is refused
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "sites list --site other.example" on papyrus
    Then the answer is the error "unknown_site"

  Scenario: today runs through the read tool
    Given an editor connected to a site that has turned on the unified tools
    And the site answers Today with one responsibility that ran
    When the editor runs "today --runs" on papyrus
    Then the answer is Today for the day "2026-12-07" with its runs listed
    And the same command without --runs leaves the runs out

  Scenario: The new commands are not offered as named tools
    Given an editor connected to a site that has turned on the unified tools
    When the editor lists the tools the site offers
    Then no tool is named sites_list or today_show
    And asking for sites_list by name is refused
