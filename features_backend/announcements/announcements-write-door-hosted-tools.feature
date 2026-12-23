@backend @announcements-write-door-hosted
Feature: The hosted tools write a person's Delivery decisions through the write door
  The hosted tools run with the AWS lane setting (`PAPYRUS_GRAPHQL_AUTH=iam`) for their own reads, but the client they hold for a call carries the signed-in person's token. A person's token
  may not write Delivery records, so every Delivery decision (release, review change, retry, withdraw) goes through the announcements write door, whatever lane the host runs in.
  The command line's own AWS lane (`--auth iam`) still writes with its own role.

  Scenario: A person's session on a host in the AWS lane sends a release through the door
    Given a host running in the AWS lane
    When a call holding a person's own token releases a Delivery
    Then the release goes through the write door

  Scenario: A read is not sent through the write door
    Given a host running in the AWS lane
    When a call holding a person's own token shows the announcement settings
    Then the call does not go through the write door

  Scenario: A resume or a bigger budget puts blocked Deliveries back through the door, not with the person's token
    Given a Delivery blocked because the budget was reached and another that is ready
    When a person's session lifts the budget guard
    Then only the blocked Delivery is handed to the write door
