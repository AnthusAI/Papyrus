Feature: A newsroom editor can search X with the publication's existing connection
  The search does not post and does not give a credential to the caller.
  An admin opts in with a separate budget; the server refuses unauthorized or over-budget searches before contacting X.

  Scenario: A person sees only public posts and can replay the capture
    Given a dedicated site has an existing connected X account and a search cap for one page
    When a signed-in editor requests opportunities
    Then only a public author's post and an estimated-cost receipt are returned
    And X receives one fixed GET search without a second page

  Scenario: Agents and users from another tenant cannot spend the site's search allowance
    Given a dedicated site has an existing connected X account and a search cap for one page
    When a CLI credential, a reader, an IAM role, and a foreign editor try to search
    Then the search is refused without reserving money or touching X

  Scenario: The stored cap cannot be exceeded by another search
    Given a dedicated site has an existing connected X account and a search cap for one page
    When a signed-in editor requests opportunities twice
    Then the second search is stopped before contacting X

  Scenario: An agent cannot turn on or reprice paid discovery
    Given a dedicated site has an existing connected X account and a search cap for one page
    When an admin's CLI credential tries to change the stored search settings
    Then the search allowance and price are unchanged

  Scenario: The opted-in CLI runs one capped search for the admin who granted it
    Given a dedicated site has an existing connected X account and a search cap for one page
    When a newsroom admin enables access for their own signed-in CLI
    And wrong-principal, wrong-client, and foreign CLI credentials try that grant before the owner
    Then unauthorized CLI searches reserve nothing and the owner gets exactly one bounded GET

  Scenario: A provider refusal is safe to show and still counts against the reservation cap
    Given a dedicated site has an existing connected X account and a search cap for one page
    When X rate limits the first search and the editor tries once more
    Then the rate limit is actionable and no second provider request is sent

  Scenario: A person revokes CLI access without disabling their browser search
    Given a dedicated site has an existing connected X account and a search cap for one page
    When a newsroom admin enables access for their own signed-in CLI
    And the admin revokes the CLI access
    Then the formerly granted CLI cannot spend and the browser editor can still search
