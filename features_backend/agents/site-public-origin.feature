Feature: Every wake carries the site's public address the deploy named
  A run that links to a Story needs the site's public address: the announce agent checks a post's link against it and the newsletter assembler links each blurb with it.
  The deploy already knows that address from the site's own configuration and names it once, as PAPYRUS_SITE_ORIGIN, on each function and build step that starts a run.
  The wake carries it, the runner hands it to the run, and a run started by a clock, by a change to a Story or a Delivery, or by an editor's Run now all have the same address.
  Nobody types it in by hand, and an address that is not a plain https origin is never passed on.

  Scenario: A scheduled tick carries the site's public address and the run sees it
    Given the deploy names the site's public address "https://machines.example"
    When the schedule step makes the entry for a weekly tick of the assembler
    Then the entry's wake carries the site address "https://machines.example"
    And the run that wake starts is given "https://machines.example" as the site's address

  Scenario: The schedule step refuses a list's tick when the deploy named no public address
    Given the deploy names no public address for the site
    When the schedule step is asked for a weekly tick of the assembler
    Then it is refused, saying the deploy gave the step no public address

  Scenario: A change to a Delivery wakes the announce agent with the site's public address
    Given the deploy names the site's public address "https://machines.example"
    When a Delivery changes and the change feed makes the announce agent's wake
    Then that wake carries the site address "https://machines.example"

  Scenario: An address that is not a plain https origin is not passed on
    Given the deploy names the site's public address "http://machines.example/posts"
    When a Delivery changes and the change feed makes the announce agent's wake
    Then that wake carries no site address

  Scenario: Run now carries the site's public address
    Given the deploy names the site's public address "https://machines.example"
    When an editor starts an automation with Run now
    Then the started run's wake carries the site address "https://machines.example"

  Scenario: A Story version's stored editorial check is read by its key
    Given a Story version with a stored editorial check holding no findings
    When the hard floor reads the version's doubts
    Then it finds none, and asks the site for that one check by its key
