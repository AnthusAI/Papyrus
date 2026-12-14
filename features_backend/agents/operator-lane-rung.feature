Feature: A person or an agent on the operator lane sets an agent's rung
  The site's operator credentials (--auth iam, the AWS credentials the deploy uses) already write the agent policy directly. Whoever runs the command with them,
  a person or an agent, is an admin by those credentials, since the operator lane has no signed-in token to read the admin group from (Ryan, 2026-12-13: no step asks whether the
  actor is a person; agent permissions wait for Dogwood). The change is recorded with the actor's own name.

  Background:
    Given a site with no agent policy saved yet

  Scenario: A person with the operator credentials raises a rung
    When a person with the site's operator credentials runs set-rung for "translate" to "draft" because "Start translating" and applies it
    Then the command succeeds and applied the change
    And the site's policy is version 1 and "translate" is at "draft"

  Scenario: An agent with the operator credentials raises a rung
    When an agent with the site's operator credentials runs set-rung for "translate" to "draft" because "Start translating" and applies it
    Then the command succeeds and applied the change
    And the site's policy is version 1 and "translate" is at "draft"
