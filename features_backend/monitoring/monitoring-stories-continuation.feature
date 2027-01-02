@backend @monitoring-stories-continuation
Feature: A monitor-stories plan too long for one invocation is continued by a follow-up until it is complete
  The router's Lambda has ten minutes. On 2026-12-02 the plan for machines-on-machines used all of them reading the publication and building each item's connections, and
  died before it wrote its head row, so nothing was queued or drafted. The plan now stores each step as it goes and stops cleanly when the time is short; this feature
  is what happens next. A plan the time stopped after it wrote some steps is not left for the next day: the router's handler starts the function again, asynchronously,
  with the plan's id. That follow-up reads the publication with a whole time budget of its own, skips every step the stored plan already holds, writes the rest into the
  same plan with the next numbers, and ends when nothing is left unplanned. While a plan is still being planned no worker finishes it, so the plan's one log line and its
  review come once, after its last step. There is no limit on how many follow-ups a plan may need and no limit on how much it plans. A stage of the plan is never begun
  without the time for it, and a follow-up for a plan that has finished does nothing. The model, the pages, the backends and the queues are fakes in these scenarios.

  Background:
    Given a router with the publication "example-site", the story queue and no monitorStories setting

  Scenario: A plan that cannot be written in one invocation continues in follow-ups and completes
    Given 8 accepted References for the queued run
    And a plan writes 3 steps to a request, and has the time for one request
    When the router plans its daily monitor stories
    Then the log line for "example-site" says stopped by time with 3 steps planned and 5 left unplanned
    And a follow-up for that plan is asked for
    When the follow-ups run until none is asked for
    Then the invocations wrote 3, 3 and 2 steps of one plan
    And the story queue holds steps 1 to 8 of that one plan, each once
    When the story worker takes every step off the queue
    Then 8 story drafts are filed by the workers, one per Reference
    And the worker logs that the plan finished with 8 drafted and no failed step

  Scenario: A plan still being planned is not finished by the steps already drafted
    Given 8 accepted References for the queued run
    And a plan writes 3 steps to a request, and has the time for one request
    When the router plans its daily monitor stories
    And the story worker takes every step off the queue
    Then 3 story drafts are filed by the workers, one per Reference
    And the plan has not finished
    When the follow-ups run until none is asked for
    And the story worker takes every step off the queue
    Then 8 story drafts are filed by the workers, one per Reference
    And the worker logs that the plan finished with 8 drafted and no failed step

  Scenario: A follow-up that writes nothing asks for no further follow-up
    Given 8 accepted References for the queued run
    And a plan writes 3 steps to a request, and has the time for one request
    When the router plans its daily monitor stories
    And the router has no time left for a plan to write
    And the follow-up runs
    Then the log line for "example-site" says stopped by time with 5 steps left unplanned
    And no follow-up is asked for
    And 3 steps are on the story queue, in the message group "example-site"

  Scenario: A plan the time stops before its first step is stored and continued
    Given 4 accepted References for the queued run
    And the router has no time left for a plan to write
    When the router plans its daily monitor stories
    Then no step is queued and the plan is stored with no step, still being planned
    And a follow-up for that plan is asked for
    When the router has its time again
    And the follow-ups run until none is asked for
    Then the invocations wrote 0 and 4 steps of one plan
    And the story queue holds steps 1 to 4 of that one plan, each once
    When the story worker takes every step off the queue
    Then 4 story drafts are filed by the workers, one per Reference
    And the worker logs that the plan finished with 4 drafted and no failed step

  Scenario: A plan stopped before its first step whose follow-up has no time either waits for the next daily run
    Given 4 accepted References for the queued run
    And the router has no time left for a plan to write
    When the router plans its daily monitor stories
    And the follow-up runs
    Then the log line for "example-site" says stopped by time with 4 steps left unplanned
    And no follow-up is asked for
    And no step is queued and the plan is stored with no step, still being planned

  Scenario: The next day's run continues a plan whose follow-up never came
    Given 8 accepted References for the queued run
    And a plan writes 3 steps to a request, and has the time for one request
    When the router plans its daily monitor stories
    And the story worker takes every step off the queue
    And the router plans its daily monitor stories the next day
    Then the log line for "example-site" says it continued the plan of the first run, with 3 steps planned
    And the story queue holds steps 1 to 6 of that one plan, each once, across both runs

  Scenario: A stage of the plan is not begun without the time for it
    Given 4 accepted References for the queued run
    And the router has time for the vector pass and nothing after it
    When the router plans its daily monitor stories
    Then the plan did not read the site's context
    And nothing of the plan is stored and no step is queued
    And the log line for "example-site" says it stopped by time before the context
    And no follow-up is asked for

  Scenario: A second run of a finished plan does nothing
    Given 5 accepted References for the queued run
    And a plan writes 3 steps to a request, and has the time for one request
    When the router plans its daily monitor stories
    And the follow-ups run until none is asked for
    And the story worker takes every step off the queue
    Then the worker logs that the plan finished with 5 drafted and no failed step
    When the follow-up for that plan runs again
    Then the follow-up wrote no row, queued no step and says the plan has finished
    And no follow-up is asked for
