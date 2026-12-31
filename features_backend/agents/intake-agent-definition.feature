Feature: The intake agent is a core agent definition that starts nothing until a site turns it on
  The engine ships one definition for the standing responsibility "intake": the agent that captures a new Reference's text, summarises it and, for a
  research paper, extracts its structure, so that an editor sees the Reference ready. It runs the procedure the monitoring router starts today for each new
  Reference. It wakes when a Reference is created, runs one at a time for each Reference, is safe to repeat and is paid, on the work tier. It never accepts
  or rejects a Reference and never writes over text a person pasted. A definition is registered switched off on every site, so shipping it changes nothing
  anywhere: a site turns it on only when the router's own start for the same procedure is turned off, so one path starts a capture and never two. The
  definition names no rung for the agent: how far it goes is the site's agent policy.

  Scenario: The engine ships the intake agent definition
    When the engine's core definitions are validated
    Then the set is accepted
    And the core set holds the definition "intake" for the responsibility "intake"

  Scenario: The intake agent wakes when a Reference is created and runs one at a time for each Reference
    When the engine's core definitions are validated
    Then the definition "intake" has the tier "work"
    And the definition "intake" runs one at a time by "subject"
    And the definition "intake" is paid and safe to repeat

  Scenario: Each operation is named at the lowest rung of the operation table
    When the engine's core definitions are validated
    Then every operation of the definition "intake" is named at the lowest rung the operation table allows

  Scenario: The intake agent never accepts or rejects a Reference and never overwrites a person's text
    When the engine's core definitions are validated
    Then the definition "intake" must never "Accept or reject a Reference"
    And the definition "intake" must never "Overwrite text a person pasted"

  Scenario: The definition names no rung for the agent
    When the engine's core definitions are validated
    Then the definition "intake" names no rung, pause, budget or model
