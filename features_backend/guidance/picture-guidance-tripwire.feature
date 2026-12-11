Feature: A picture saved without its guidance is noticed
  An agent that puts a picture on a Story without having read the guidance for it is told so plainly, with the command to run. The write still
  succeeds, unless the site asks for a receipt every time; then it is refused before anything is written. The server keeps no session, so what
  counts as having read the guidance is evidence in the call: a receipt a guidance read returned, or the record a rendered figure carries.

  Background:
    Given a site whose figure rules are at version 4, whose design system is at version 3 and whose image guidelines are at version 7
    And a Story "story-1" filed in the section "news"

  Scenario Outline: A picture saved with no receipt warns and is still saved
    When an agent <write>, with no guidance receipt
    Then the write was made
    And the answer's warnings include "guidance-not-read"
    And a hint "<id>" of kind "required" has the command "<command>"
    And its why says "<words>"

    Examples:
      | write                                                       | id              | command                                                  | words                                                 |
      | saves a new version of "story-1" that adds a figure         | tripwire.figure | papyrus figures rules show --with-design-system          | figure rules (version 4) and design system (version 3) |
      | applies a candidate to "story-1" as its cover               | tripwire.image  | papyrus images style resolve --story story-1 --use cover | image guidelines version 7                            |

  Scenario: A figure that was checked is quiet
    When an agent saves a new version of "story-1" that adds a figure, quoting "figure-rules@4+design@3"
    Then the write was made with no "guidance-not-read" warning and no required hint

  Scenario Outline: The design system changed since it was read
    When an agent saves a new version of "story-1" that adds a figure, quoting "<receipt>"
    Then the answer's warnings include "guidance-not-read"
    And a hint "<id>" of kind "required" has the command "papyrus figures rules show --with-design-system"
    And its why says "<words>"

    Examples:
      | receipt                 | id                      | words                                        |
      | figure-rules@4+design@2 | tripwire.design-changed | changed since you read it (version 2, now 3) |

  Scenario: A cover applied with the style for this section is quiet, and with another section's it warns
    When an agent applies a candidate to "story-1" as its cover, quoting "style@7:news:cover-photo"
    Then the write was made with no "guidance-not-read" warning and no required hint
    When an agent applies a candidate to "story-1" as its cover, quoting "style@7:sport:cover-photo"
    Then the answer's warnings include "guidance-not-read"

  Scenario: A rendered figure is quiet without the flag
    Given a pictures folder whose figure record carries the receipt "figure-rules@4+design@3"
    When an agent saves the pictures folder into "story-1" with no guidance flag
    Then the write was made with no "guidance-not-read" warning and no required hint

  Scenario: A text-only save never warns
    When an agent saves a new version of "story-1" that changes only its text, with no guidance receipt
    Then the write was made with no "guidance-not-read" warning and no required hint

  Scenario: A site with no guidance never warns
    Given a site that stores no figure rules of its own, no design system and no image guidelines
    When an agent saves a new version of "story-1" that adds a figure, with no guidance receipt
    Then the write was made with no "guidance-not-read" warning and no required hint

  Scenario: A save quoting the receipt of a procedure run's context pack is quiet
    When an agent saves a new version of "story-1" that adds a figure, quoting "design@3+image@7:news"
    Then the write was made with no "guidance-not-read" warning and no required hint

  Scenario: A site that requires the receipt refuses, and writes nothing
    Given the site's setting "requireGuidanceReceipt" is on
    When an agent saves a new version of "story-1" that adds a figure, with no guidance receipt
    Then the hosted tool refuses the write with "guidance_required"
    And the refusal carries a hint "tripwire.figure" of kind "required"
    And "story-1" has no new version

  Scenario: A person is never refused, and is not warned
    Given the site's setting "requireGuidanceReceipt" is on
    When a person saves a new version of "story-1" that adds a figure, with no guidance receipt
    Then the write was made with no "guidance-not-read" warning and no required hint
