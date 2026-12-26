Feature: Video thumbnails are captured from the command line and from the hosted tools
  The capture-thumbnails command of work item B07 previews by default and runs on the caller's own sign-in. The command line fetches each picture on the caller's own
  connection. A hosted call has no connection of its own, so the site's staff door fetches the picture through the one safe fetch and keeps our copy; it may write only in the
  folder of these copies. The caller's own request then records the copy on the Reference. A video platform may refuse a cloud address, and a refusal is never recorded as
  "this video has no thumbnail". Everything here is in memory.

  Background:
    Given a B07 thumbnail site with 4 videos that have no thumbnail

  Scenario: A preview asks no platform and stores nothing
    When a B07 thumbnail preview is run from the hosted tools
    Then the B07 thumbnail answer lists 4 videos as "would_fetch"
    And the B07 thumbnail door was never asked

  Scenario: An agent captures thumbnails for a named person
    When a B07 thumbnail write is run from the hosted tools by an agent of "ed@example.test"
    Then every B07 thumbnail video holds the path of a stored copy
    And the B07 thumbnail door was told an agent acts for "ed@example.test"

  Scenario: A platform that refuses the site's server leaves the videos for the command line
    Given the B07 thumbnail platform refuses the site's server
    When a B07 thumbnail write is run from the hosted tools by an agent of "ed@example.test"
    Then the B07 thumbnail run stops after 3 refusals with exit code 3
    And no B07 thumbnail video holds anything
