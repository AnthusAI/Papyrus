Feature: Editors skip a waiting item and catch an agent up on their own sign-in
  The skip-trigger and catch-up commands run from the command line and the hosted tools through the staff door, with no AWS login. The door changes only a waiting row of the
  site's own publication, and it starts a paid agent only within the site's budget.

  Scenario Outline: An editor or an admin skips a waiting item
    Given a B01 skip site signed in as an <role>
    When the B01 skip caller skips the waiting item from <surface>
    Then the B01 skip item is skipped by "person: edie@example.test"

    Examples:
      | role   | surface          |
      | editor | the command line |
      | editor | the hosted tools |
      | admin  | the hosted tools |

  Scenario: An agent's skip names the agent and the person it acts for
    Given a B01 skip site signed in as an editor
    When a B01 skip agent skips the waiting item
    Then the B01 skip item is skipped by "agent: agent-1, for edie@example.test"

  Scenario: The door finds the monitoring table with no setting on the site
    Given a B01 skip site signed in as an editor
    And the B01 skip account names its monitoring table in the monitoring stack's parameter
    When the B01 skip caller skips the waiting item from the hosted tools
    Then the B01 skip item is skipped by "person: edie@example.test"
    And the B01 skip door read only the parameter "/papyrus/monitoring/table-name"

  Scenario: An account with no monitoring table is told so
    Given a B01 skip site signed in as an editor
    And the B01 skip account has no monitoring table
    When the B01 skip caller skips the waiting item from the hosted tools
    Then the B01 skip call is refused saying "no monitoring table"
    And the B01 skip item still waits

  Scenario: An account with no group is refused
    Given a B01 skip site signed in as an account with no group
    When the B01 skip caller skips the waiting item from the hosted tools
    Then the B01 skip call is refused saying "editors and admins"
    And the B01 skip item still waits

  Scenario Outline: An editor or an admin sees what an agent missed
    Given a B01 skip site signed in as an <role>
    When the B01 skip caller asks what the agent missed
    Then the B01 skip answer lists one missed wake and nothing was started

    Examples:
      | role   |
      | editor |
      | admin  |

  Scenario: A paid agent is not started when the budget is spent
    Given a B01 skip site signed in as an editor
    And the B01 skip site has spent its budget
    When the B01 skip caller sends the agent what it missed
    Then the B01 skip answer refuses, saying "budget", and nothing was started

  Scenario: Sending is refused in plain words while the door may not start agents
    Given a B01 skip site signed in as an editor
    When the B01 skip caller sends the agent what it missed
    Then the B01 skip answer exits with 1, saying "Sending is not available on your sign-in yet", and nothing was started
