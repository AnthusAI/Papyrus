Feature: The listener index names the automation a definition is registered onto
  A wake carries the id of the agent's Automation record, and the runner and the policy gate read that record by it. A definition that landed on an automation
  adopted before the definitions existed is listed under that automation's id, so its wakes find a record to run under.

  Scenario: A definition registered onto an adopted automation is listed under that automation
    Given a site whose rating automation is named "site.rating" and adopted as the rate responsibility
    And the site's definitions are applied
    When the site's listener index is built from the registered automations
    Then the index lists "site.rating" as an agent
    And the index does not list "rate" as an agent

  Scenario: A definition that no automation carries is left out and reported
    Given a site with no automations
    When the site's listener index is built from the registered automations
    Then every definition is reported as not registered yet
