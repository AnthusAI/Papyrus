Feature: A person starts a job on their own sign-in and the site's runner does it
  An editor or an admin starts work through the staff door, with no AWS login. The door makes the run record and one wake. The runner checks everything again and sets the money
  aside before anything paid runs.

  Scenario: A job is started, done and read
    Given a jobs site
    When a jobs editor starts the "free-example" job
    Then the jobs answer names the run "job-free-example-000001"
    When the jobs runner takes the wake
    Then the jobs run "job-free-example-000001" is "completed" with the outcome "acted"
    And the jobs run "job-free-example-000001" was started by "person: edie@example.test"

  Scenario: A second start names the job that is under way
    Given a jobs site
    When a jobs editor starts the "free-example" job
    And a jobs editor starts the "free-example" job
    Then the jobs answer is refused as "already_running", naming "job-free-example-000001"

  Scenario: An editor may not start an admin's job
    Given a jobs site
    When a jobs editor starts the "admin-example" job
    Then the jobs answer is refused as "not_authorized"
    And no jobs run was made

  Scenario Outline: A field that would change what the runner does is refused
    Given a jobs site
    When a jobs editor starts the "paid-example" job with the extra field "<field>"
    Then the jobs answer is refused as "invalid_input"
    And no jobs run was made

    Examples:
      | field           |
      | paid            |
      | command         |
      | appsyncEndpoint |
      | startedBy       |

  Scenario: Two paid jobs cannot both take the last of the budget
    Given a jobs site with a budget of $0.15 that another job is using
    When a jobs editor starts the "paid-example" job
    And the jobs runner takes the wake
    Then the jobs run "job-paid-example-000001" is "completed" with the outcome "nothing"
    And the jobs run "job-paid-example-000001" ended because "budget_reached"
    And the jobs work was never begun

  Scenario: A job that has not started is canceled at once
    Given a jobs site
    When a jobs editor starts the "free-example" job
    And a jobs editor cancels the run "job-free-example-000001"
    And the jobs runner takes the wake
    Then the jobs run "job-free-example-000001" ended because "canceled"
    And the jobs work was never begun

  Scenario: An agent's run is not a job and cannot be canceled as one
    Given a jobs site
    And an agent's run "procedure-run-1" on the jobs site
    When a jobs editor cancels the run "procedure-run-1"
    Then the jobs answer is refused as "not_found"

  Scenario: A wake that names another site's address runs nothing
    Given a jobs site
    When a jobs editor starts the "free-example" job
    And the jobs runner takes the wake with another site's address in it
    Then the jobs runner refused the wake
    And the jobs work was never begun
