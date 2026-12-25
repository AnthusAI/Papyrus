Feature: Reference previews are stored through the staff door on the caller's own sign-in
  The enrich-images command of work item B07 runs from the command line and the hosted tools. The caller's token lists the References; the staff door reads each page,
  checks that its picture is a real one from a public address and writes the one preview attachment, which editors may not write themselves.

  Background:
    Given a B07 preview site with one Reference whose page declares a picture

  Scenario Outline: An editor stores a preview from either surface
    When a B07 preview is asked for by an editor from <surface>
    Then the B07 preview answer mentions "withImage=1"
    And the B07 preview site stored one attachment with role "preview" and sort key "002-preview"

    Examples:
      | surface          |
      | the command line |
      | the hosted tools |

  Scenario: A dry run stores nothing
    When a B07 preview dry run is asked for by an editor
    Then the B07 preview answer mentions "dry-run"
    And the B07 preview site stored no attachment

  Scenario: What is not a real picture is not kept
    Given the B07 preview picture is refused by the safe fetch
    When a B07 preview is asked for by an editor from the hosted tools
    Then the B07 preview answer mentions "withoutImage=1"

  Scenario: A reader is refused by the door itself
    When a B07 preview is asked for with a reader's token
    Then the B07 preview call is refused mentioning "editors and admins"
    And the B07 preview site stored no attachment

  Scenario: An agent acts for a named person
    When a B07 preview is asked for by an agent of an editor
    Then the B07 preview records name "ed@example.test" and say an agent asked
