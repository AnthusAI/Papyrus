Feature: The story commands answer with what happened and name the right person
  An operator or an agent reads a story command's answer to learn what it did. A command that creates a Story answers with the Story's lineage id and the
  id of its first version, because every other command takes that id as the story to work on. A command that fails answers nothing and writes nothing, so a
  refused or failed write never claims success. A reference link records who added it from the sign-in the site sees (the person's name and the way they signed
  in), and a label typed on the command line cannot name someone else because no such flag exists.

  Background:
    Given a Story with one saved version and one Reference for the story edge checks

  Scenario: Creating a Story answers with its lineage id and first version id
    When the story edge checks create a Story titled "A new story"
    Then the output has the Story's lineage id and the version id of its first version

  Scenario: A Story that could not be created prints no result
    When the story edge checks create a Story and the save fails
    Then the story edge command prints no result
    And the story edge command fails

  Scenario: A move that could not be saved prints no result
    When the story edge checks move the Story to "reporting" and the save fails
    Then the story edge command prints no result
    And the story edge command fails

  Scenario: A new version that could not be saved prints no result
    When the story edge checks save a new version and the save fails
    Then the story edge command prints no result
    And the story edge command fails

  Scenario: A move that was saved answers that the stage changed
    When the story edge checks move the Story to "reporting"
    Then the move answers that the stage changed

  Scenario: A reference link that could not be saved prints no result
    When the story edge checks link the Reference and the save fails
    Then the story edge command prints no result
    And the story edge command fails

  Scenario: A signed-in person links a reference and is recorded as who added it
    When a signed-in person "Ada Example" links the Reference
    Then the link records "Ada Example via cli" as who added it

  Scenario: A signed-in person cannot name someone else on a link
    When a signed-in person "Ada Example" links the Reference naming "Someone Else" as the author
    Then the command is refused because the flag is not one it takes
    And no record is written for the story edge checks
