Feature: Distinguish a connected agent from the person who approves
  A staff member can connect an agent to a publication, and the agent then works as that person. Approval stays human: the Newsroom
  client the person signs in with can approve a delegation or any other human-only decision, while the agent's own sign-in client
  cannot. The site's Cognito user pool admits every one of its clients, so the backend names the exact client IDs it trusts and
  treats any token from another client, or from none, as untrusted.

  Scenario: A new agent client attempts a human-only operation
    Given a staff member has a verified MCP agent session and a delegation request
    When the agent attempts to approve its delegation
    Then the system refuses it
    And the member can still approve as a person through an authorized newsroom session

  Scenario: A signed-in user presents a token from an unexpected client
    Given the token comes from the site's user pool and has an editor group
    When it names neither the newsroom nor a registered agent audience
    Then the curation gate denies it
    And no privileged operation is run

  Scenario: An agent's decision is the verified person's with an AI note
    Given a staff member has a verified MCP agent session
    When the agent accepts a Reference
    Then the decision is recorded as that person's
    And it carries the agent's name and the signed-in note
    And a session without the staff role changes nothing

  Scenario: Duplicated or incomplete client settings trust no agent client
    Given the backend names the same client for the agent and the newsroom, or names no newsroom client
    When the clients of a token are classified
    Then no agent client is trusted and the Newsroom is not trusted on an ambiguous setting

  Scenario: Only the Newsroom's own client is a person's for person-only routes
    Given the agent policy and announcements routes name the Newsroom client as person-only
    When a token from the MCP agent client, the CLI client or the Newsroom client is checked
    Then only the Newsroom client counts as a person
    And no configured client means no credential is a person's

  Scenario: Newsroom chat accepts only the Newsroom client
    Given a verified staff access token from another app client of the same pool
    When the newsroom chat identity is resolved
    Then newsroom chat has no identity for that token

  Scenario: The existing newsroom, CLI and operator identities keep working
    Given a site that signs its CLI in on its own client
    When the Newsroom, the CLI and an operator on AWS credentials each use their usual routes
    Then each keeps the permissions it had before an agent client existed

  Scenario: A linked Alexa client decides as the person but manages no delegation
    Given a site whose Alexa account-linking client is named to the curation gate
    When a linked editor votes through that client and tries to approve or revoke a delegation
    Then the vote is the person's with a signed-in note
    And the delegation routes refuse the session
