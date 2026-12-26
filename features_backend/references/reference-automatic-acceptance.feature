@backend @reference-automatic-acceptance
Feature: A confident prediction nobody voted on is accepted automatically, on a bar that slides down as editors curate
  A monitor delivers each Reference as pending, with the Cyclotron's verdict: a label and how sure it is. Editors Accept or Reject, but
  not everything gets a vote. Twice a day the automatic acceptance looks at each publication's pending References and accepts one by
  itself when three things are true. The Cyclotron's verdict is the publication's positive label. The Cyclotron is at least as sure as
  the bar. And nobody voted for as long as the editors normally take, learned from this publication's own vote latency (the 90th
  percentile by default), which is a fixed week until editors have cast 20 votes on References that arrived after the scale went live (an older backlog's catch-up votes never set it). That wait is measured from the moment a Reference first became visible in
  the curation queue (the time of its first prediction, written once), never from when it was created, so a backlog that editors reach late does
  not stretch it. A Reference that is not in the queue yet, with no prediction, is not a candidate; it is counted in the log line, never measured from its
  creation. The bar is a sliding scale driven by how much the editors have
  curated, not by whether they agreed: with no editor votes on positive verdicts it is the start bar, 0.98 by default, and every human
  vote, accepted or rejected, slides it down along a smooth curve toward the floor bar, 0.85 by default, the gap halving every 75 votes
  by default. It never rises. Wrong acceptances early on are expected; an editor's Reject is how the Cyclotron gets more accurate, and the
  bar does not punish it. Every site uses this one rule; only the three curve settings and the wait quantile are per site. The feature is
  on for every publication unless its router configuration says "autoAccept": {"enabled": false}. An automatic acceptance is written
  like an editor's accept, except that its actor is "auto:cyclotron", so the router never sends it to the Cyclotron as an editor's label,
  and its reason says what it rested on. An editor can still Reject or re-Accept it; that is an ordinary vote. A Reference an editor has
  touched is never changed. The sliding scale is for what arrives after it goes live on a site: its first run records when it started, once and
  for good, and only References created at or after that moment are candidates. The pending pile that predates it is never accepted by it; editors, or
  a bulk accept, handle that. The Cyclotron is a fake in these scenarios and nothing touches production.

  Background:
    Given a router with the publication "anth-us" and no autoAccept setting

  Scenario: A pending backlog that predates the first run is never accepted
    Given the sliding scale has not run on "anth-us" yet
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line for "anth-us" says the sliding scale started at the time of this run, with 1 older pending
    And the since row for "anth-us" holds the time of the first run

  Scenario: A run accepts at most 50 and leaves the rest for the next run
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And the sliding scale first ran on "anth-us" 10 days ago
    And 60 pending References delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the log line for "anth-us" says status "ran", 40 votes, bar 0.94, candidates 50 and accepted 50

  Scenario: A Reference arriving after the first run, above the bar, is accepted after the wait
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And the sliding scale first ran on "anth-us" 10 days ago
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the log line for "anth-us" says the sliding scale started 10 days ago, with 0 older pending

  Scenario: A Reference delivered before the sliding scale started stays pending even above the bar
    Given the sliding scale first ran on "anth-us" 3 days ago
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line for "anth-us" says the sliding scale started 3 days ago, with 1 older pending

  Scenario: The since moment is recorded once and never moves
    Given the sliding scale has not run on "anth-us" yet
    When the router runs its automatic acceptance
    And the router runs its automatic acceptance an hour later
    Then the since row for "anth-us" holds the time of the first run
    And the log line for "anth-us" says the sliding scale started at the time of this run, with 0 older pending

  Scenario: A dry run previews the would-be accepts, lowest confidence first, and writes nothing
    Given the sliding scale first ran on "anth-us" 10 days ago
    And the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 99% confidence
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the dry run lists 2 examples with the lowest confidence first
    And the Reference stays pending

  Scenario: The preview of a monitor's pass reads what the router's pass reads and chooses the same References
    Given the publication's autoAccept setting is {"startBar": 0.9, "floorBar": 0.85, "agreementOverride": {"by": "ada@example.test", "reason": "preview scenario"}}
    And the sliding scale first ran on "anth-us" 10 days ago
    And a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 93% confidence
    And a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 95% confidence
    And a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 70% confidence
    When the operator previews the monitor's pass for "anth-us"
    Then the preview lists 2 examples and nothing was written
    When the router runs its automatic acceptance
    Then the References the router's pass accepted are the ones the preview listed

  Scenario: A dry run writes no since row
    Given the sliding scale has not run on "anth-us" yet
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 99% confidence
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the dry run reports it would record the time of the run as since and accept 0
    And there is no since row for "anth-us"

  Scenario: With no votes, only a very confident verdict is accepted, with no wait to learn
    Given a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the log line for "anth-us" says status "ran", 0 votes, bar 0.98, candidates 1 and accepted 1
    And the log line has no learned delay
    And its reason names the 99.0% confidence, the bar 98.0% and 0 votes

  Scenario: With no votes, a verdict below the start bar stays pending
    Given a pending Reference delivered 1 day ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line for "anth-us" says status "ran", 0 votes, bar 0.98, candidates 0 and accepted 0

  Scenario: Confirming votes lower the bar
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the log line for "anth-us" says status "ran", 40 votes, bar 0.94, candidates 1 and accepted 1
    And its reason names the 95.0% confidence, the bar 94.0% and 40 votes
    And its reason names the 2.0 days delay

  Scenario: More curation means a lower bar
    Given the editors accepted 150 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 89% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the log line for "anth-us" says status "ran", 150 votes, bar 0.88, candidates 1 and accepted 1

  Scenario: Rejections never raise the bar
    Given the editors rejected 150 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 89% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the log line for "anth-us" says status "ran", 150 votes, bar 0.88, candidates 1 and accepted 1

  Scenario: The editors' wait is measured from the queue, not from creation
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days of reaching the queue, though created 20 days before
    And a pending Reference created 20 days ago that reached the curation queue 3 days ago, which the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the log line has a learned delay of 2 days from 40 samples

  Scenario: An agent labelling a backlog does not set the editors' wait
    Given 40 References the Cyclotron was 90% sure were relevant were accepted by "Claude" with the recorded actor kind "agent"
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the log line has no learned delay
    And the log line counts 40 agent votes not timed

  Scenario: Votes on a backlog that reached the queue before the scale went live do not set the wait
    Given the editors accepted 40 References that reached the queue 20 days ago, each within 30 days, on a site whose scale went live 10 days ago
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the log line has no learned delay
    And the log line counts 40 backlog votes not timed

  Scenario: A few timed votes already set the wait, and the votes still slide the bar
    Given the sliding scale first ran on "anth-us" 10 days ago
    And the editors accepted 19 References that reached the queue 9 days ago, each within 1 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 99% confidence
    And a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the log line has a learned delay of 1 days from 19 samples
    And the log line for "anth-us" says status "ran", 19 votes, bar 0.96, candidates 2 and accepted 2

  Scenario: A Reference that reached the queue more recently than the editors' usual time stays pending however old it is
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days of reaching the queue, though created 20 days before
    And a pending Reference created 20 days ago that reached the curation queue 1 days ago, which the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line for "anth-us" says status "ran", 40 votes, bar 0.94, candidates 0 and accepted 0

  Scenario: A Reference with no recorded queue arrival is counted and never a candidate
    Given a pending Reference delivered 5 days ago with no prediction that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line counts 1 pending and 0 votes without a queue arrival

  Scenario: Nothing is accepted before the editors' usual time has passed
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 1 day ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line for "anth-us" says status "ran", 40 votes, bar 0.94, candidates 0 and accepted 0

  Scenario: A prediction below the bar stays pending
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 70% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line for "anth-us" says status "ran", 40 votes, bar 0.94, candidates 0 and accepted 0

  Scenario: A prediction that the item is not relevant is never accepted
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged not relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending

  Scenario: A Reference an editor reopened is left alone
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    And an editor reopened that Reference
    When the router runs its automatic acceptance
    Then the Reference stays pending

  Scenario: A vote counts by the actor kind it recorded, whatever name is on it
    Given 3 References the Cyclotron was 90% sure were relevant were accepted by "Papyrus content CLI" with the recorded actor kind "human"
    And 2 References the Cyclotron was 90% sure were relevant were rejected by "Ryan via TI-c46828 E2E agent" with the recorded actor kind "human"
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the log line counts 5 votes and 0 unclassified

  Scenario: An agent's vote on a named person's recorded instruction counts as that person's
    Given 2 References the Cyclotron was 90% sure were relevant were accepted by the agent "Claude" on the recorded instruction of "user:sub-1"
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the log line counts 2 votes and 0 unclassified

  Scenario: An agent's own vote counts, and a Cyclotron, rule or catalog acceptance never does
    Given 2 References the Cyclotron was 90% sure were relevant were accepted by "ChatGPT" with the recorded actor kind "agent"
    And 2 References the Cyclotron was 90% sure were relevant were accepted by "auto:cyclotron" with the recorded actor kind "cyclotron"
    And 2 References the Cyclotron was 90% sure were relevant were accepted by "auto:rule" with the recorded actor kind "rule"
    And 2 References the Cyclotron was 90% sure were relevant were accepted by "biblicus-import" with the recorded actor kind "catalog"
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the log line counts 2 votes and 0 unclassified

  Scenario: A vote with no recorded actor kind is left out and counted as unclassified, never guessed from its name
    Given 4 References the Cyclotron was 90% sure were relevant were accepted by "Ryan via TI-c46828 E2E agent" with no recorded actor kind
    And 3 References the Cyclotron was 90% sure were relevant were rejected by "Papyrus content CLI" with no recorded actor kind
    And 2 References the Cyclotron was 90% sure were relevant were accepted by "editor@example.test" with no recorded actor kind
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the log line counts 0 votes and 9 unclassified
    And the log line has no learned delay

  Scenario: The system's own machine labels with no recorded actor kind are machines, not unclassified
    Given 3 References the Cyclotron was 90% sure were relevant were accepted by "auto:cyclotron" with no recorded actor kind
    When the operator dry-runs the automatic acceptance for "anth-us"
    Then the log line counts 0 votes and 0 unclassified

  Scenario: An automatic acceptance does not slide the bar
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And the Cyclotron accepted 30 more References automatically that it was 95% sure about
    When the router runs its automatic acceptance
    Then the log line for "anth-us" says status "ran", 40 votes, bar 0.94, candidates 0 and accepted 0

  Scenario: Switching it off with "enabled": false
    Given the publication's autoAccept setting is {"enabled": false}
    And the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And there is no log line for "anth-us"

  Scenario: The start bar, floor bar, half-life and delay quantile are settings, and bad values are refused
    Then the autoAccept setting {"startBar": 0.99, "floorBar": 0.9, "halfLifeVotes": 10, "latencyQuantile": 0.5} is accepted as written
    And the autoAccept setting {"startBar": 1.2} is refused
    And the autoAccept setting {"floorBar": 0} is refused
    And the autoAccept setting {"startBar": 0.8, "floorBar": 0.9} is refused
    And the autoAccept setting {"halfLifeVotes": 0} is refused
    And the autoAccept setting {"latencyQuantile": 0} is refused
    And the autoAccept setting {"enabled": "yes"} is refused
    And the autoAccept setting {"precision": 0.9} is refused
    And the autoAccept setting {"maximum": 10} is refused

  Scenario: A site where editors agree with the Cyclotron too seldom at the bar accepts nothing
    Given the publication has no agreement override
    And the editors accepted 30 References the Cyclotron was 99% sure were relevant, each within 2 days
    And the editors rejected 20 References the Cyclotron was 99% sure were relevant, each within 2 days
    And a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line says the site is held because "30 of 50 votes (60%)"

  Scenario: A site with too few editor votes at the bar to know their agreement accepts nothing
    Given the publication has no agreement override
    And a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the log line says the site is held because "0 votes at or above the bar"

  Scenario: A site where editors agree 90% of the time at the bar accepts
    Given the publication has no agreement override
    And the editors accepted 45 References the Cyclotron was 99% sure were relevant, each within 2 days
    And the editors rejected 5 References the Cyclotron was 99% sure were relevant, each within 2 days
    And a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the log line says the site is not held

  Scenario: An admin's choice lifts the hold, and the Reference's reason says who and why
    Given an admin lifted the hold for low agreement as "ada@example.test" because "Ryan asked for it on 2026-12-26"
    And the editors accepted 30 References the Cyclotron was 99% sure were relevant, each within 2 days
    And the editors rejected 20 References the Cyclotron was 99% sure were relevant, each within 2 days
    And a pending Reference delivered 8 days ago that the Cyclotron judged relevant with 99% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the log line says the hold was lifted by "ada@example.test"
    And its reason says the hold was lifted by "ada@example.test" because "Ryan asked for it on 2026-12-26"

  Scenario: A hold needs both who and why to be lifted
    Then the autoAccept setting {"agreementOverride": {"by": "ada@example.test"}} is refused
    And the autoAccept setting {"minimumAgreement": 0} is refused

  Scenario: Every site uses the same rule
    Then the sites "anth-us", "threat-intelligence" and "machines-on-machines" with no autoAccept setting all slide on the same curve

  Scenario: The router sends nothing about an item it accepted, to the Cyclotron or anyone else
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the Reference records an automatic accept by the Cyclotron that is not a human label and no Message is written

  Scenario: A monitor that delivers by a fixed rule has its delivery accepted on delivery
    Given the monitor delivers by a fixed rule that takes every collected item
    And a pending Reference the router is about to deliver for "anth-us"
    When the router delivers the item
    Then the Reference is accepted by "auto:rule"
    And its reason names the monitor "hn" and the rule "every collected item"
    And the Reference records an automatic accept by the rule that is not a human label and no Message is written

  Scenario: Switching it off keeps a rule monitor's delivery pending for an editor
    Given the monitor delivers by a fixed rule that takes every collected item
    And the publication's autoAccept setting is {"enabled": false}
    And a pending Reference the router is about to deliver for "anth-us"
    When the router delivers the item
    Then the Reference stays pending

  Scenario: The backfill lists the pending deliveries of a rule monitor without changing them
    Given the site "distinctive" whose monitor "ttab" delivered 35 pending References by its rule
    When the operator runs references accept-automatically for "distinctive" as a dry run
    Then the backfill lists 35 deliveries from "ttab" and nothing was written

  Scenario: The backfill accepts them by rule, and an editor's own vote is left alone
    Given the site "distinctive" whose monitor "ttab" delivered 35 pending References by its rule
    And an editor already rejected one of them
    When the operator runs references accept-automatically for "distinctive"
    Then 34 deliveries are accepted by "auto:rule" and the editor's Reject stands

  Scenario: The backfill leaves Cyclotron-decided deliveries to the confidence rules
    Given the site "distinctive" whose monitor "ttab" delivered 35 pending References by its rule
    And the monitor "hn" delivered 3 pending References the Cyclotron judged relevant
    When the operator runs references accept-automatically for "distinctive" as a dry run
    Then the backfill lists 35 deliveries from "ttab" and nothing was written

  Scenario: An automatic acceptance moves the Newsroom's reference counts as an editor's Accept does
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the Newsroom summary was told 1 References moved from pending to accepted in "knowledge-corpus-anth-us"

  Scenario: Nothing accepted means nothing changes in the Newsroom summary
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 1 day ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference stays pending
    And the Newsroom summary was not changed

  Scenario: A rule monitor's delivery moves the counts too
    Given the monitor delivers by a fixed rule that takes every collected item
    And a pending Reference the router is about to deliver for "anth-us"
    When the router delivers the item
    Then the Reference is accepted by "auto:rule"
    And the Newsroom summary was told 1 References moved from pending to accepted in "knowledge-corpus-anth-us"

  Scenario: The backfill tells the summary once for the whole pass
    Given the site "distinctive" whose monitor "ttab" delivered 35 pending References by its rule
    And an editor already rejected one of them
    When the operator runs references accept-automatically for "distinctive"
    Then 34 deliveries are accepted by "auto:rule" and the editor's Reject stands
    And the Newsroom summary was told 34 References moved from pending to accepted in "knowledge-corpus-distinctive"

  Scenario: An unreachable summary never undoes an acceptance
    Given the Newsroom summary cannot be reached
    And the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And a pending Reference delivered 5 days ago that the Cyclotron judged relevant with 95% confidence
    When the router runs its automatic acceptance
    Then the Reference is accepted by "auto:cyclotron"
    And the Reference stays accepted

  Scenario: An editor's confirmation of an automatic acceptance counts as a human vote
    Given the editors accepted 40 References the Cyclotron was 90% sure were relevant, each within 2 days
    And the Cyclotron accepted a Reference automatically that an editor then confirmed, 3 days after delivery
    When the router runs its automatic acceptance
    Then the log line counts 41 votes

