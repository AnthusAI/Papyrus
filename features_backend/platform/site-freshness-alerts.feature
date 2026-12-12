Feature: A site whose published work is not going live tells the operator
  On 2026-12-11 Machines on Machines' listing rebuilds failed from about 6:45 AM to 12:19 PM Eastern, and its projection dead-letter
  queue held more than 600 dropped renders, and no alarm said so: a session noticed by chance. Now every site with a projection has two
  alarms. A schedule asks the site's content-actions function every fifteen minutes how long its oldest unfinished build has waited
  without progress, reading the publish-job ledger in the projection lock table by key, never by a scan; at an hour the site is behind.
  And any projection task dead-lettered in the last hour raises the dead-letter alarm. Neither alarm has an action: the operator listener
  hears every alarm in the account and sends one triage-ready email, beside the SNS email, which is unchanged.

  Scenario: A quiet site with nothing waiting reports zero and never alarms
    Given a site whose publish-job ledger has no build waiting
    When the freshness check runs
    Then the oldest unfinished build has waited 0 minutes
    And the freshness metric line reports 0 minutes and 0 unfinished builds for the content-actions function

  Scenario: A site whose last builds all finished is fresh, however long ago it published
    Given a site whose item-pages pass finished 300 minutes ago
    When the freshness check runs
    Then the oldest unfinished build has waited 0 minutes

  Scenario: A Story queued for its pages for 75 minutes makes the site late
    Given a site with a Story "story-1" queued for its pages 75 minutes ago and never started
    When the freshness check runs
    Then the oldest unfinished build has waited 75 minutes
    And the waiting builds name "story-1"
    And that is at or above the alarm's threshold of 60 minutes

  Scenario: A long pass that keeps making progress is not late
    Given a site whose item-pages pass was requested 80 minutes ago and started its latest part 12 minutes ago
    When the freshness check runs
    Then the oldest unfinished build has waited 12 minutes

  Scenario: A pass that failed counts from its request until a newer request replaces it
    Given a site whose item-pages pass was requested 90 minutes ago and failed
    When the freshness check runs
    Then the oldest unfinished build has waited 90 minutes
    And the waiting builds name "__item-pages__"

  Scenario: The check reads by key only
    Given a site with a Story "story-1" queued for its pages 5 minutes ago and never started
    When the freshness check runs
    Then the lock table was read only with GetItem, for the build queue, the item-pages pass and "story-1"

  Scenario: Every dedicated site with a projection gets the schedule and both alarms, with no alarm action
    The shared tier is left out: it names its own alarms with its stack prefix and already watches its projection dead-letter queue.
    Given the site backend source
    Then each site with a projection gets the dead-letter growth alarm and the published-pages freshness check
    And the operator catalog explains the freshness alarm, the dead-letter growth alarm and the scheduled-publishing dead-letter alarm by name
