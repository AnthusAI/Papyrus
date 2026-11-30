Feature: The runner tells every run when it will be stopped, and a stopped run still has its cost
  The procedure runner stops a procedure's process after the time limit it configured for the automation (`timeoutSeconds`, the Lambda's own time less the room
  it keeps for recording). A procedure that can stop itself safely needs to know when: the runner puts that moment, as seconds since the epoch, in the environment of
  every child process it starts, a person's run and an agent's run alike, and a procedure reads it from there (the translation run stops itself before it and asks for
  its own next wake; no number is typed into the procedure). Every model call a procedure's tools make is also written, as it is made, to a log the runner names for
  the child. When the runner has to stop a child, or the child leaves no result, it reads that log, so the calls made until then are counted and the run's cost is
  never "unknown".

  Scenario: Every child is told the moment the runner will stop it
    When the runner starts a procedure whose limit is 840 seconds
    Then the child's environment holds the moment 840 seconds after the start
    And a process the runner did not start has no deadline

  Scenario: A child the runner stopped has its model calls counted
    Given a child that made two model calls and was still translating when the runner stopped it
    When the runner reads what the child left
    Then the outcome says the child timed out after the limit and carries both calls
    And the run's usage counts 2 calls and has a cost

  Scenario: A child that died without a result has its model calls counted
    Given a child that made one model call and exited without a result
    When the runner reads what the child left
    Then the outcome carries that call and the run's cost is known

  Scenario: A line the child was cut off writing is left out
    Given a child whose log ends in half a line
    When the runner reads what the child left
    Then only the complete calls are counted
