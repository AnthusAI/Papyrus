@backend @monitoring-auto-accept-status
Feature: Each site's automatic acceptance shows its bar, the votes behind it and what would move it
  Automatic acceptance accepts a confident, unvoted Reference on a bar that slides down with every editor vote. Until now the numbers behind that
  lived only in the monitoring table, in a log line and in the run receipt, so an editor could not tell what bar their site was at or how far it was
  from the next one. Every real pass now keeps one status row for its publication, overwritten each run: the editor votes counted, the bar, the learned
  wait, when the sliding scale started, how many References it accepted (in the last run and in all since the row began), how many older pending
  References it left to editors and how many votes had no recorded decider. The Monitoring view reads that row by its key, one read for each routed
  publication, and serves it with a plain sentence that says what would move the bar: the next whole percent below it and the number of votes at which
  it gets there, or that the bar has settled near its floor. The console's Monitoring page, "papyrus monitors list" and the same command over MCP show
  what the view serves. A dry run writes nothing. A site whose pass has not run says so, a site with automatic acceptance switched off says that, and a
  monitor that delivers by a fixed rule has no bar to show.

  Background:
    Given a router with the publication "anth-us" and no autoAccept setting

  Scenario: A pass leaves a status the Monitoring view explains in plain words
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And the sliding scale first ran on "anth-us" 10 days ago
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    And a pending Reference delivered 12 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then an editor of "anth-us"'s site is served an active status with 40 votes, a bar of 94%, 1 accepted and 1 older pending
    And the status says "at 53 votes it reaches 93% (13 more)"
    And the status says "A Reference waits 2.0 days before it is accepted"

  Scenario: The accepted count keeps adding up across runs and says since when it counts
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And the sliding scale first ran on "anth-us" 10 days ago
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    And another pending Reference arrives that the Cyclotron judged relevant with 96% confidence
    And the router runs its automatic acceptance an hour later
    Then an editor of "anth-us"'s site is served a status with 2 accepted in all and 1 in the last run
    And the status counts from the time of the first run

  Scenario: A site with no votes says it uses the fixed wait and what the first step is
    Given the sliding scale first ran on "anth-us" 10 days ago
    When the router runs its automatic acceptance
    Then an editor of "anth-us"'s site is served an active status with 0 votes, a bar of 98%, 0 accepted and 0 older pending
    And the status says "A Reference waits 7.0 days before it is accepted, a fixed wait"
    And the status says "at 9 votes it reaches 97% (9 more)"

  Scenario: A bar that has settled near its floor says so
    Given the sliding scale first ran on "anth-us" 10 days ago
    And the editors accepted 700 References the Cyclotron was 90% sure were relevant, each within 2 days
    When the router runs its automatic acceptance
    Then the status says "it has settled near its floor of 85% and goes no lower"

  Scenario: A dry run writes no status
    Given the sliding scale first ran on "anth-us" 10 days ago
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 99% confidence
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then there is no status row for "anth-us"
    And an editor of "anth-us"'s site is told the sliding scale has not run yet

  Scenario: A site whose pass has not run is told so
    Then an editor of "anth-us"'s site is told the sliding scale has not run yet

  Scenario: A site with automatic acceptance switched off is told that
    Given the publication's autoAccept setting is {"enabled": false}
    Then an editor of "anth-us"'s site is told automatic acceptance is turned off

  Scenario: A monitor that delivers by a fixed rule has no bar to show
    Given the monitor delivers by a fixed rule that takes every collected item
    Then an editor of "anth-us"'s site is told the monitor delivers by a fixed rule

  Scenario: The command line and MCP list the same status as the console
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And the sliding scale first ran on "anth-us" 10 days ago
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then "papyrus monitors list" carries the same status row the Monitoring view serves
    And the monitors list over MCP carries the same status row
    And the command line's overview prints a line for "anth-us" with its bar and what would move it
