Feature: The scheduled collect is a safety net that asks only about overdue jobs
  A finished decision reaches the newsroom through the Decision Ready bell the moment the lab rings it. The collect that runs every few
  minutes is only for a job whose bell never came, so it asks about a job only once the job is overdue, longer after it was posted than a
  healthy decision takes. A job that is still running is asked about again after twice as long each time, so a stuck job costs a handful
  of questions a day, not one at every run. The wait is kept on the job's small pointer row, so a question that learns nothing writes no
  story, and the overdue jobs are read from an index, never by looking through every waiting story.

  Background:
    Given a router with three stories whose lab jobs are still running

  Scenario: A job that is not yet overdue is not asked about
    When the scheduled collect runs just before the jobs become overdue
    Then the lab received no call
    And no story, discovery or pointer was read

  Scenario: An overdue job is asked about once and then waits longer
    When the scheduled collect runs once the jobs are overdue
    Then each job was asked about once
    And each job's wait before the next question is the first wait
    When the scheduled collect runs again before that wait is over
    Then the lab received no further call
    When the scheduled collect runs when that wait is over
    Then each job's wait before the next question is twice the first wait

  Scenario: A stuck job costs a handful of questions in a day
    When the scheduled collect runs every two minutes for a day
    Then each job was asked about nine times in that day
    And no story was written

  Scenario: A question that learns nothing writes no story
    When the scheduled collect runs once the jobs are overdue
    Then no story was written and only the pointers moved

  Scenario: The bell asks at once whatever the wait
    Given the jobs were asked about once and are now waiting
    When the bell rings for the first job
    Then the lab was asked about only that job

  Scenario: A collect that finds nothing overdue leaves no run receipt
    When the scheduled collect runs just before the jobs become overdue
    Then no run receipt was written for it
