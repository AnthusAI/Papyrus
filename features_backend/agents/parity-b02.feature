Feature: Procedures are registered on an admin's own sign-in
  The core procedures are registered from the command line and the hosted tools on the caller's own sign-in, with no AWS call. Registering a procedure file stores code the
  procedure runner executes, so an agent quotes the admin who instructed it. Schedules and the listener index stay with the site's deploy.

  Scenario: Both surfaces say the same about what registering would change
    Given a B02 site with no procedures registered
    When a B02 admin previews the core procedures from the command line and from the hosted tools
    Then both B02 answers are the same and name 21 new procedures
    And the B02 site was not written to

  Scenario: Registering the core procedures records who did it
    Given a B02 site with no procedures registered
    When a B02 agent of an admin registers the core procedures from the hosted tools
    Then every B02 row names "ada@example.test" and "agent-1"

  Scenario: Registering procedures is for admins
    Given a B02 site with no procedures registered
    When a B02 editor registers the core procedures from the hosted tools
    Then the B02 call is refused mentioning "admin group"
    And the B02 site was not written to

  Scenario: An agent may not register procedure code without quoting its person
    Given a B02 site with no procedures registered
    When a B02 agent of an admin registers a procedure file without quoting anyone
    Then the B02 call is refused mentioning "on-instruction-of"
    And the B02 site was not written to
