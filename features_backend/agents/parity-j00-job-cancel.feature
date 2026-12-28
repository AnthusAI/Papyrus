Feature: People stop a job from the command line and the hosted tools
  The procedures runs cancel command asks the staff door to cancel a job run, on the caller's own sign-in with no AWS login. The door checks the role of the job's own kind, so an
  editor may stop a job an editor could have started, whoever started it, an admin may stop any job and a reader may stop none. The command says whether the job ended at once or was
  asked to stop, and the run keeps who canceled and why.

  Scenario Outline: A job that has not started ends at once
    Given a J00 cancel site signed in as an <role>
    And the J00 cancel site has a queued "free-example" job
    When the J00 cancel caller cancels the job from <surface>
    Then the J00 cancel answer exits 0 and starts with "job-free-example-000001\tcanceled"
    And the J00 cancel run ended as canceled by "person: edie@example.test"

    Examples:
      | role   | surface          |
      | editor | the command line |
      | editor | the hosted tools |
      | admin  | the hosted tools |

  Scenario: A job under way is asked to stop
    Given a J00 cancel site signed in as an editor
    And the J00 cancel site has a queued "free-example" job
    And the J00 cancel job is running
    When the J00 cancel caller cancels the job from the hosted tools
    Then the J00 cancel answer exits 0 and starts with "job-free-example-000001\tcancelRequested"
    And the J00 cancel run records a cancel request

  Scenario: An editor may not cancel an admin's kind of job
    Given a J00 cancel site signed in as an editor
    And the J00 cancel site has a queued "admin-example" job
    When the J00 cancel caller cancels the job from the hosted tools
    Then the J00 cancel answer exits 2
    And the J00 cancel run is still queued

  Scenario: An agent needs the instruction and quote to cancel an admin's kind of job
    Given a J00 cancel site signed in as an admin
    And the J00 cancel site has a queued "admin-example" job
    When the J00 cancel agent cancels the job without a quote
    Then the J00 cancel answer exits 2
    And the J00 cancel run is still queued
    When the J00 cancel agent cancels the job quoting an instruction
    Then the J00 cancel answer exits 0 and starts with "job-admin-example-000001\tcanceled"

  Scenario: A job that has already ended is not canceled again
    Given a J00 cancel site signed in as an editor
    And the J00 cancel site has a queued "free-example" job
    When the J00 cancel caller cancels the job from the hosted tools
    And the J00 cancel caller cancels the job from the hosted tools
    Then the J00 cancel answer exits 2
