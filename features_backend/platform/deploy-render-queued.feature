Feature: A deploy render that cannot run yet is queued, never reported done
  On the 2026-12-14 Machines on Machines deploy, another projection held the site's lease, the deploy render logged "skipped" and answered ok,
  and CloudFormation recorded the new render fingerprint. A redeploy of the same commit then does not render, and the site kept its old static
  files. A render that could not run is queued in the build queue (the one the item-pages pass uses), where the lease holder's drain, or the task
  scheduled with it, renders it as soon as the lease is free. The log and the custom resource's answer say "queued".

  Scenario: A held lease queues the render
    Given another projection holds the site's lease
    When the deploy render task meets it
    Then the deploy-render task did not fail
    And the result says the render was queued
    And the deploy render is waiting in the build queue
    And the drift alarm is told once

  Scenario: The queued render runs when the lease is free
    Given another projection holds the site's lease
    And the deploy render task met it
    When the lease is free and the queued render's task runs
    Then the site's shell was rendered once
    And the item pages are queued behind it

  Scenario: A drain renders the deploy before stories and the item pages
    Then the drain order is the deploy render, then stories, then the item pages
