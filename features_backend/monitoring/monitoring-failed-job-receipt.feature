Feature: A job the lab ended failed is dropped, whatever its refusal code
  Cyclotron answers a poll for a job that ended failed with HTTP 409 and the body
  {"status": "failed", "code": <the refusal code>}. The code names why (provider_failed, reconciliation_required and
  others). The job is terminal whatever the code, so the router drops it and counts the attempt, and the next
  route sweep posts the story again under a new request id. The collector never posts and never backs a story off
  for a dead job, so it does not ask about it again. A code that is a stop condition of the lab itself, such as
  run_busy, is still a refusal of the caller and keeps its own handling.

  Background:
    Given a router for three publications with a combined Cyclotron endpoint
    And the monitor has collected a story that every publication could use

  Scenario: A failed receipt with provider_failed clears the job and the collector does not ask again
    Given the story holds a combined job and the lab answers its poll with a failed receipt coded provider_failed
    When the collector runs
    Then the story no longer holds the job and its attempt is counted
    And the story is not posted again
    And the story is not backed off
    When the collector runs again
    Then the lab is not asked about the dead job again

  Scenario: The next route sweep posts a story whose job failed again
    Given the story holds a combined job and the lab answers its poll with a failed receipt coded provider_failed
    And the collector has run
    When the lab recovers and the router sweeps
    Then the story is posted again once
    And the story is decided and delivered

  Scenario: A reconciliation_required receipt still behaves as before
    Given the story holds a combined job that the lab reports as reconciled
    When the router sweeps the collected story
    Then the story is posted again once
    And the story is decided and delivered

  Scenario: A busy lab's refusal is not a failed job
    Given the story holds a combined job and the lab answers its poll with a failed receipt coded run_busy
    When the collector runs
    Then the run stops because the lab is busy
    And the story is not posted again
