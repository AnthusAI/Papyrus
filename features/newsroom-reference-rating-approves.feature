@brand-agnostic
Feature: Rating a Reference approves it
  Ryan, 2026-12-06: rating a Reference approves it. A star on a pending, rejected or archived Reference accepts it as the person who rated, through the
  ordinary accept path, so it carries that person's name and the same note. A person's star on an acceptance nobody made (the router's, an agent's)
  confirms it as theirs and keeps its Section, a person's own acceptance is left as it was, and clearing a rating never changes the status.
  The same rule holds for an agent's star from the hosted MCP, through the same guarded decision as an agent's accept: it accepts a pending, rejected
  or archived Reference, and an acceptance already made stays as it was, because an agent's session is never a person's confirmation. A rejection a
  person made stays rejected: a person's rejection wins over an agent's star (Ryan, 2026-12-09).
  These scenarios run the real curation handler against its fixtures (scripts/test-reference-review-api.ts).

  Scenario: Rating a pending, rejected or archived Reference accepts it
    Given the curation handler and a Reference that is pending, rejected or archived
    When a signed-in editor rates each of them
    Then each is accepted by that editor with the note saying the rating accepted it

  Scenario: Rating confirms an automatic acceptance and leaves a person's acceptance alone
    Given the curation handler and a Reference the router accepted and another a person accepted
    When a signed-in editor rates both
    Then the router's acceptance becomes the editor's and keeps its Section, and the person's acceptance keeps its author and reason

  Scenario: Clearing a rating never changes the status
    Given the curation handler and a pending Reference
    When a signed-in editor clears its rating
    Then the Reference is still pending

  Scenario: A star from an agent follows the same rule through the guarded decision
    Given the curation handler and the hosted MCP agent route for References
    When an agent rates a pending, a rejected, an archived and an automatically accepted Reference
    Then the pending, rejected and archived ones are accepted as agent decisions and the automatic acceptance is left as it was

  Scenario: A person's rejection wins over an agent's star
    Given the curation handler and the hosted MCP agent route for References
    When an agent rates a Reference a person rejected
    Then the rating is saved and the Reference stays rejected by that person
