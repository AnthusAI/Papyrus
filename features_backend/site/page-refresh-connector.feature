Feature: The connector starts a page re-render and says how it ended
  The connector's function is stopped after 25 seconds, so a page refresh over
  the connector never waits for the render. It starts the re-render, answers at
  once with a job key, and a second command, stories page status, says how the
  job ended with the failure reason. Tagging a Story says plainly that its
  re-render started and is not confirmed yet, or that it could not be started.

  Scenario: The refresh answers at once with the job key and does not wait
    Given a site that schedules page re-renders as jobs
    When an agent refreshes the page of the Story over the connector
    Then the answer names the job key and the command that says how it ended
    And the connector asked the site once and did not ask how the job stood

  Scenario: The status says a failed re-render failed, and why
    Given a site whose re-render job failed because the projection lease was held
    When an agent asks how the page re-render of the Story ended
    Then the state is "failed"
    And the reason mentions the projection lease

  Scenario: The status says a running re-render is not a failure
    Given a site whose re-render job is still running
    When an agent asks how the page re-render of the Story ended
    Then the state is "running"

  Scenario: A background re-render waits for a busy site as long as the function may run
    Given a function invocation with 900 seconds left
    When a scheduled page re-render task starts
    Then it waits for the projection lease for the time left less the drain reserve
