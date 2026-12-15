Feature: Monitors are data changed through the site's own API
  Any kind of monitor is created, changed, enabled and disabled with the same commands on the command line and over MCP. A site changes its own monitors and its own routing to a
  shared one; the source of a shared monitor, and the spend settings of an X monitor, have narrower owners. A refusal lists every problem, and every change is recorded.

  Scenario: A new monitor is created disabled, with a hint
    Given a site admin
    When the admin creates an X news monitor with valid settings and routing to the site
    Then the monitor exists, is disabled and the answer says how to enable it
    And the change is recorded with who made it and that it touched spend settings

  Scenario: A refusal lists every problem
    Given a site admin
    When the admin creates a feed monitor with two settings that do not exist and no address
    Then the refusal names both unknown settings and the missing address
    And no monitor exists

  Scenario: The command line and the MCP show the refusal's reason, not only its code
    Given a site that refuses a monitor with two problems
    When an editor runs the monitor create command
    Then the command's error says why and names both problems

  Scenario: An editor cannot change spend settings
    Given an X news monitor made by the site's admin
    When a site editor raises its read cap
    Then the change is refused saying the spend settings are an admin's
    And the cap is unchanged

  Scenario: A site changes only its own routing to a shared monitor
    Given a shared monitor that routes to the site
    When a site editor changes the monitor's source settings
    Then the change is refused saying the source is shared
    When a site editor changes the site's routing entry
    Then the routing entry changes

  Scenario: Another site sees nothing of a monitor and cannot change its routing
    Given a shared monitor that routes to the site
    When an editor of another site lists the monitors
    Then the monitor list shows nothing
    When that editor changes the routing
    Then the change is refused

  Scenario: A site pauses a shared monitor for itself and resumes it
    Given a shared monitor that routes to the site
    When a site editor disables the shared monitor
    Then the monitor is paused for the site and still enabled for everyone else
    When a site editor enables the shared monitor
    Then the monitor is no longer paused for the site

  Scenario: Run now starts the collector for a monitor the caller may change
    Given an X news monitor made by the site's admin
    When a site editor enables it and runs it now for the searches mode
    Then the collector was asked to run it once, ignoring the interval, for that mode only
    And the answer says the run started in the background
