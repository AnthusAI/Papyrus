Feature: A post that went on X is withdrawn through the site's runner from the command line and the connector alike
  The command line and the connector hold no right to the site's X channel; the site's runner does. Withdrawing a post that went records the request on the Delivery, hands it to the runner,
  and the runner deletes the post as one fixed step, recording who asked. A refusal by X is written on the Delivery and flagged for a person, and a request that waits is never sent twice.
  Nothing here posts to or deletes from a real X account.

  Scenario: Withdrawing a sent post records the request and hands it to the runner
    Given a post that went out on X and a site wired to hand withdrawals to its runner
    When an editor withdraws the post
    Then the answer says the withdrawal is requested by that editor
    And exactly one withdrawal wake is on the queue for that Delivery
    And the Delivery still reads sent and its history says the withdrawal was requested

  Scenario: Asking again while the request waits sends nothing more
    Given a post that went out on X and a site wired to hand withdrawals to its runner
    When an editor withdraws the post
    And an editor withdraws the post
    Then exactly one withdrawal wake is on the queue for that Delivery

  Scenario: The runner deletes the post and withdraws the Delivery as the one who asked
    Given a post that went out on X and a site wired to hand withdrawals to its runner
    When an editor withdraws the post
    And the runner takes the withdrawal
    Then the Delivery reads withdrawn by that editor and the post was deleted once

  Scenario: A refusal by X is written on the Delivery and flagged
    Given a post that went out on X and a site wired to hand withdrawals to its runner
    When an editor withdraws the post
    And the runner takes the withdrawal while X refuses
    Then the Delivery still reads sent and its history says the deletion failed and why
    And one flag is raised for a person

  Scenario: A lane with no runner wiring says so
    Given a post that went out on X and a site that cannot hand withdrawals to its runner
    When an editor withdraws the post
    Then the withdrawal is refused as service unavailable and nothing is on the queue
