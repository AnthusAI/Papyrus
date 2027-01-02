Feature: A Story's next step is a hint with the exact command
  An agent working on a Story is told which steps are open and the exact command that does each, with the Story's own id, version and revision
  filled in. A value only the agent or a person knows, such as a reason, the stars or what was found, is a flag to add, never a guess. The same
  hints follow the procedure and every write that changes the Story's text or stage.

  Scenario Outline: An open step names the command that does it
    Given a Story whose open steps are "<open>"
    When the answer to "stories procedure show" for the Story is built
    Then a hint "<id>" of kind "<kind>" has a command that starts "<command>"
    And the hint lists "<flag>" among the flags to add

    Examples:
      | open          | id                           | kind        | command                                                             | flag                |
      | draft         | stories.next.draft           | recommended | papyrus stories save-revision story-1 --version-id story-1-v1       | --reason            |
      | rated         | stories.next.rated           | recommended | papyrus stories set-rating story-1 --version-id story-1-v1 --revision | --stars           |
      | concepts      | stories.next.checklist-step  | recommended | papyrus stories steps complete story-1 --step concepts              | --note              |
      | review_people | stories.next.review-step     | related     | papyrus stories steps complete story-1 --step review_people         | --note              |

  Scenario: An open coverage check points to the lookup before the pitch, not to the generic findings hint
    Given a Story whose open steps are "coverage"
    When the answer to "stories create" for the Story is built
    Then no hint "stories.next.checklist-step" is offered

  Scenario Outline: The publish step and the move to the next stage
    Given a Story whose open steps are "<open>"
    When the answer to "stories procedure show" for the Story is built
    Then a hint "<id>" of kind "<kind>" has a command that starts "<command>"

    Examples:
      | open    | id                           | kind        | command                                                                   |
      | coverage | stories.next.coverage       | recommended | papyrus stories coverage --story story-1                                  |
      | publish | stories.next.publish         | recommended | papyrus stories publish story-1 --version-id story-1-v1                   |
      | publish | stories.next.set-stage       | related     | papyrus stories set-stage story-1 --version-id story-1-v1 --revision      |

  Scenario: The publish hint says every step is closed only when no other required step is open
    Given a Story whose open steps are "illustration,publish"
    When the answer to "stories procedure show" for the Story is built
    Then no hint "stories.next.publish" is offered

  Scenario: A write that changes the Story answers with the same hints and no suggest list
    Given a Story whose open steps are "draft"
    When the answer to "stories save-revision" for the Story is built
    Then a hint "stories.next.draft" of kind "recommended" has a command that starts "papyrus stories save-revision story-1"
    And the answer has no suggest list

  Scenario Outline: A saved revision points to the draft in the site's layout
    Given a Story whose open steps are "draft"
    When the answer to "<write>" for the Story is built
    Then a hint "<id>" of kind "recommended" has a command that starts "papyrus stories preview show story-1"

    Examples:
      | write                            | id                         |
      | stories save-revision            | stories.preview.after-save |
      | stories save-revision-from-files | stories.preview.after-save |

  Scenario Outline: A saved revision also gives the address to show a person the draft before it is published
    Given a Story whose open steps are "draft"
    When the answer to "<write>" for the Story is built
    Then a hint "<id>" of kind "recommended" has a command that starts "papyrus stories preview link story-1"

    Examples:
      | write                            | id                              |
      | stories save-revision            | stories.preview.link.after-save |
      | stories save-revision-from-files | stories.preview.link.after-save |
