Feature: Editors and their agents raise, withdraw and follow review requests on their own sign-in
  Review requests can be raised, withdrawn, waited for, read back as steering and marked applied from the command line and from the hosted tools with the
  person's own site sign-in and no AWS credentials. Who is told about reviews is read by an admin and set by an admin. The record names the person and the agent.

  Scenario: An editor raises and withdraws a review request
    Given a review parity site with the signed-in role "editor"
    When the person raises a flag review about the story "story-1"
    And the person withdraws that review request
    Then the review request on the site is withdrawn
    And the review request was raised by "ed@example.test"

  Scenario: An agent's request is recorded with the person it acts for
    Given a review parity site with the signed-in role "editor"
    When the agent of the person raises a flag review about the story "story-1"
    Then the review request was raised by "agent-1 (agent of ed@example.test)"

  Scenario: A wait on the hosted tools is one bounded poll
    Given a review parity site with the signed-in role "editor"
    When the person raises a soft review about the story "story-1" and waits on the hosted tools
    Then the wait answers pending

  Scenario: An editor cannot set who is told
    Given a review parity site with the signed-in role "editor"
    When the person sets the recipients to the admin role
    Then the call is refused as for the admin group

  Scenario: An admin sets and shows who is told
    Given a review parity site with the signed-in role "admin"
    When the person sets the recipients to the admin role
    And the person shows the recipients
    Then the recipient roles are "admin"
