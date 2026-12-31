Feature: Automations are enforced, costed and can be run by hand
  Step one recorded an automation: a trigger bound to a procedure. Step two makes the record real for monitor
  automations. The monitoring router reads the automation before it starts a procedure, so a disabled automation
  starts nothing, and an automation at its concurrency limit defers another start, each with a recorded reason. A
  deferred item is not lost: the router starts it on a later run when there is room. With no limit set there is no
  limit, as before. The automation's
  timeout goes to the procedure runner's deadline. The runner reports the model usage of each call, and the run
  records that usage and an estimated cost, which the history shows. A cost is never a limit on the automation: an unusually costly run,
  or one over the owner's per-run budget in the agent policy, raises a flag and is not stopped (unusual-cost.feature). An editor
  or an operator can also run the procedure now, and the run joins the automation's history. The procedure's other
  runs are listed apart, as started outside the automation. If no automation record governs a trigger, the router
  starts nothing for it: the items wait as deferred ones, one flag names the trigger, and each starts once, as soon as a record exists. If the
  router cannot read the site's automations at all, after a few tries a short while apart, it starts nothing: the
  items wait as deferred ones, one flag says so, and each starts once, as soon as the records can be read.

  Background:
    Given the TTAB monitor delivers two new decisions to Distinctive Mark with a procedure trigger

  Scenario: With no automation record that governs the trigger the router starts nothing and the items wait
    Given the site has no automation record
    When the router sweeps
    Then no procedure starts
    And both trigger rows say deferred
    And both decisions were still delivered
    And one open flag says no automation record governs the trigger

  Scenario: Records that cannot be read start nothing and the items wait
    Given the router cannot read the site's automation records
    When the router sweeps
    Then no procedure starts
    And both trigger rows say deferred
    And both decisions were still delivered
    And one open flag says the router cannot read the automations

  Scenario: An automation that runs one at a time puts its wakes in one message group
    Given the site has the TTAB automation that runs one at a time
    When the router sweeps
    Then both procedures start
    And both wakes are in the same message group

  Scenario: An automation with no serial scope keeps a message group for each decision
    Given the site has the TTAB automation with no serial scope
    When the router sweeps
    Then both procedures start
    And the two wakes are in different message groups

  Scenario: An item that waited for its automation record starts in the automation's message group
    Given the site has no automation record
    And the router sweeps
    And the site has the TTAB automation that runs one at a time
    When the router sweeps again later
    Then both wakes are in the same message group

  Scenario: A brief read failure is tried again and stops nothing
    Given the router fails to read the site's automation records twice and then reads them
    When the router sweeps
    Then both procedures start
    And no flag about the automations was raised

  Scenario: The waiting items start once each when the records can be read again
    Given the router cannot read the site's automation records
    When the router sweeps
    And the site's automation records can be read again
    And the router sweeps again later
    Then both waiting items start
    And the flag is withdrawn
    When the router sweeps again later
    Then no procedure starts

  Scenario: A record for some other trigger is not this trigger's automation
    Given the site has an automation for a different procedure
    When the router sweeps
    Then no procedure starts
    And both trigger rows say deferred

  Scenario: A disabled automation starts nothing and records why
    Given the site has the TTAB automation, disabled
    When the router sweeps
    Then no procedure starts
    And each trigger row says skipped because the automation is disabled
    And both decisions were still delivered

  Scenario: An enabled automation starts with its timeout and id
    Given the site has the TTAB automation with a timeout of 300 seconds and room for 5 at a time
    When the router sweeps
    Then both procedures start
    And the requests carry a timeout of 300 seconds and the automation id

  Scenario: A timeout longer than the runner allows is capped
    Given the site has the TTAB automation with a timeout of 5000 seconds and room for 5 at a time
    When the router sweeps
    Then the requests carry a timeout of 840 seconds

  Scenario: With no concurrency limit set, three decisions start three procedures
    Given the TTAB monitor delivers three new decisions
    And the site has the TTAB automation with no concurrency limit
    When the router sweeps
    Then 3 procedures start
    And no trigger row is deferred

  Scenario: At its limit an automation defers the rest and starts them on later runs
    Given the TTAB monitor delivers three new decisions
    And the site has the TTAB automation with room for 1 at a time
    When the router sweeps
    Then 1 procedures start
    And 2 trigger rows say deferred because of the concurrency limit
    When the router sweeps again while that run is still running
    Then no more procedures start and the 2 stay deferred
    When the running procedure finishes and the router sweeps
    Then 1 more procedure starts and 1 trigger row is still deferred
    When the running procedure finishes and the router sweeps
    Then 1 more procedure starts and no trigger row is deferred
    And every decision started exactly once

  Scenario: A deferred item is skipped if the automation is disabled while it waits
    Given the TTAB monitor delivers three new decisions
    And the site has the TTAB automation with room for 1 at a time
    When the router sweeps
    And the automation is disabled and the running procedure finishes and the router sweeps
    Then 2 trigger rows say skipped

  Scenario: A run started by hand counts against the limit
    Given the site has the TTAB automation with room for 1 at a time
    And a run started by hand is still running
    When the router sweeps
    Then no procedure starts
    And both trigger rows say deferred

  Scenario: Finished runs and runs that never reported back stop counting
    Given the site has the TTAB automation with room for 1 at a time
    And a trigger row from an hour ago still says started
    And a trigger row that completed a minute ago
    When the router sweeps
    Then only the run started in this sweep counts against the limit

  Scenario: The runner records the usage and an estimated cost of each run
    Given a procedure run that made two GPT-6 Luna calls
    When the runner records the run
    Then the run stores its model usage per call
    And the run stores an estimated cost from the price table

  Scenario: A model with no price is listed, never counted as free
    Given a procedure run that made one call to a model with no price
    When the runner records the run
    Then the run stores its model usage with the unpriced model named
    And the run stores no cost

  Scenario: A site backend that does not have the usage fields yet still gets the outcome
    Given a site backend that refuses the usage fields
    When the runner records a run that made model calls
    Then the run is recorded as completed without its usage

  Scenario: The history shows each run's cost, and a budget is no limit of the automation
    Given the site has the TTAB automation
    And a completed run that cost 8 cents and one that cost 2 cents
    When an editor opens the automation overview
    Then the 8 cent run shows its cost of 8 cents and no budget mark
    And the 2 cent run shows its cost of 2 cents and no budget mark

  Scenario: An editor sees runs of the procedure that the automation did not start
    Given the site has the TTAB automation
    And the TTAB monitor's trigger rows
    And someone ran the procedure by hand outside the automation
    When an editor opens the automation overview
    Then the run started outside the automation is listed apart from the automation's own runs

  Scenario: Run now starts the procedure and joins the run to the automation's history
    Given the site has the TTAB automation
    When an operator runs the automation now with an input
    Then the runner is started with the automation's procedure, that input and the automation's timeout
    And no monitoring row is written, and the start is a wake that runs one at a time for the automation
    And once the runner has made its run record, the automation's history lists that run as started by hand

  Scenario: Run now needs the input of the run when the record's input names an item
    Given the site has the TTAB automation
    When an operator runs the automation now without an input
    Then nothing is started because the input for this run is needed

  Scenario: Run now is refused for a disabled automation and at the limit
    Given the site has the TTAB automation, disabled
    When an operator runs the automation now with an input
    Then nothing is started because the automation is disabled
    Given the site has the TTAB automation with room for 1 at a time
    And a run started by hand is still running
    When an operator runs the automation now with an input
    Then nothing is started because the automation is at its limit

  Scenario: Run now is refused up front when the router publication names no site policy
    Given the site has the TTAB automation whose router publication names no site bucket
    When an operator runs the automation now with an input
    Then nothing is started because the router publication names no site policy
    When an operator runs the automation now with an input as a dry run
    Then nothing is started because the router publication names no site policy

  Scenario: Run now can be previewed with a dry run
    Given the site has the TTAB automation
    When an operator runs the automation now with an input as a dry run
    Then nothing is started and nothing is written

  Scenario: An editor runs the automation from the console but a reader cannot
    Given the site has the TTAB automation
    When an editor runs the automation from the console with an input
    Then the console says the run started
    When a reader runs the automation from the console with an input
    Then the console refuses the request

  Scenario: An operator's IAM role reads the overview but cannot run anything
    Given the site has the TTAB automation
    And the TTAB monitor's trigger rows
    When an operator's IAM role in the same account reads the overview
    Then the overview lists the automation "Analyze new TTAB rulings"
    When an operator's IAM role in the same account runs the automation from the console
    Then the console refuses the request
    When an identity-pool user or a role from another account reads the overview
    Then both callers are refused
