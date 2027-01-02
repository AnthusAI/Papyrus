Feature: An automation's overview reads its runs in batches and only what it shows
  An editor opens an automation and sees its recent runs. Each run is a record in the site's backend with a stored body, and reading one run at a time takes
  three round trips each. The overview of the TTAB automation read ten runs that way and ran past the Lambda's 25 seconds, so Distinctive Mark's procedures
  list failed with a timeout. The overview now reads the runs it lists, and their stored bodies' attachments, in batches, and reads the attachments of an
  outside run (a run of the procedure that another automation started) only for the outside runs it actually shows. A backend that cannot batch is refused
  plainly: a history is never read one run at a time.

  Background:
    Given a site whose TTAB automation has recent runs and one run started outside it

  Scenario: The listed runs are read in one batch, not one run at a time
    When an editor opens the TTAB automation's overview
    Then the runs were read in 1 batched request
    And no run's attachments were listed one run at a time

  Scenario: An outside run's attachments are listed only when the overview shows it
    When an editor opens the TTAB automation's overview showing 1 run
    Then the outside run's attachments were listed
    And no attachments were listed for a run the overview cuts

  Scenario: A backend that cannot batch is refused plainly
    Given the site's backend cannot batch reads
    When an editor opens the TTAB automation's overview
    Then the overview is refused saying it cannot read runs in batches
    And no run was read on its own
