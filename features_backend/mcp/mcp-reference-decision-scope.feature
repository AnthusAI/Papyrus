Feature: A Reference decision is scoped to the backend and to the version the card showed
  An agent decides a Reference through the signed-in editor's own session. A backend that carries a tenant decides only the one
  publication's References, and only when it declares that it serves one publication. A decision commits together with a check that no
  newer version of the Reference exists, so a version made at the same moment never leaves a decision on a replaced row.

  Scenario: A backend that carries a tenant and does not declare one publication refuses the decision
    Given the Reference decision handler is run against fixture backends
    Then a tenant-scoped backend without the declaration refused the decision

  Scenario: A Reference stamped for another tenant is never decided
    Given the Reference decision handler is run against fixture backends
    Then a Reference stamped for another tenant was refused and left unchanged

  Scenario: A declared tenant-scoped backend decides its own Reference under its tenant
    Given the Reference decision handler is run against fixture backends
    Then the decision committed conditioned on the backend's tenant

  Scenario: A star rating is guarded like a decision
    Given the Reference decision handler is run against fixture backends
    Then a star rating from an agent was guarded like a decision and accepted a pending Reference

  Scenario: A star rating is scoped to the backend's tenant
    Given the Reference decision handler is run against fixture backends
    Then a star rating was scoped to the backend's tenant

  Scenario: The command line's own session cannot use the agent Reference routes
    Given the Reference decision handler is run against fixture backends
    Then the command line session was refused on the agent Reference decision and rating routes and the hosted agent client was not

  Scenario: A version written before the decision refuses it
    Given the Reference decision handler is run against fixture backends
    Then a version written before the decision refused it and left the row unchanged

  Scenario: A version written after the decision is reported as stale
    Given the Reference decision handler is run against fixture backends
    Then a version written after the decision was reported as stale
