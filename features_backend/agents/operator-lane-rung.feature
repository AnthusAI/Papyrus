Feature: A person on the operator lane sets an agent's rung
  The site's operator credentials (--auth iam, the AWS credentials the deploy uses) already write the agent policy directly. A person who runs the command with them
  is an admin by those credentials, since the operator lane has no signed-in token to read the admin group from. An agent holding the same credentials is still
  an agent: it never changes the policy.

  Background:
    Given a site with no agent policy saved yet

  Scenario: A person with the operator credentials raises a rung
    When a person with the site's operator credentials runs set-rung for "translate" to "draft" because "Start translating" and applies it
    Then the command succeeds and applied the change
    And the site's policy is version 1 and "translate" is at "draft"

  Scenario: An agent with the operator credentials cannot raise a rung
    When an agent with the site's operator credentials runs set-rung for "translate" to "draft" because "Start translating" and applies it
    Then the command is refused as blocked
    And the site's policy is still version 0
