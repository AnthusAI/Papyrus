Feature: Assignment verbs a person works run on the caller's own sign-in from the command line and the hosted tools
  The verbs that claim, release, complete, cancel and reopen an Assignment, and the reads of its events, its packets and the Assignments that name a record, run the same
  function on the same sign-in from both surfaces, with no AWS call. An editor may run them. Applying a reporting packet
  writes a Message and goes through the staff door (parity-a02-packet.feature). The record of the call names the person and the agent, and no site that
  keeps Assignments without a tenant key offers them on a shared stack.

  Scenario Outline: A status verb moves the Assignment through the data API on the caller's client
    Given a site that holds one open Assignment and answers the data API's status mutations
    When an editor runs "assignments <verb>" on the assignment-status fixture through the hosted tools
    Then the assignment-status answer reads "<text>"
    And the site was asked once for that Assignment on the caller's own client

    Examples:
      | verb     | text                                          |
      | claim    | assignment\tclaim\tassignment-7\topen->claimed    |
      | release  | assignment\trelease\tassignment-7\topen->open     |
      | complete | assignment\tcomplete\tassignment-7\topen->completed |
      | cancel   | assignment\tcancel\tassignment-7\topen->canceled   |
      | reopen   | assignment\treopen\tassignment-7\topen->open     |

  Scenario: The events of an Assignment are listed oldest first
    Given a site that holds one open Assignment and answers the data API's status mutations
    When an editor runs "assignments events" on the assignment-status fixture through the hosted tools
    Then the assignment-status answer ends with "assignments\tevents\tassignment-7\t2"

  Scenario: An agent's call is recorded with the person and the agent
    Given a site that holds one open Assignment and answers the data API's status mutations
    When an agent of an editor claims the Assignment through the hosted tools
    Then the assignment audit record names the person "ed@example.test" and the agent "agent-1"

  Scenario: No assignment verb is offered on a shared stack or on a tenant backend with unkeyed rows
    Then every moved assignment verb is withheld on a shared stack and on a tenant backend
