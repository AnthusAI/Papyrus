@backend @assignments
Feature: A signed-in editor moves an Assignment with the data API's status mutations
  An editor signed in with `papyrus login` claims, releases, completes, cancels and reopens Assignments from the command line. The
  signed-in lane may not write Assignment, AssignmentEvent or ModelAttachment rows itself: those raw model mutations belong to the
  operator. So each command asks the data API's own mutation for that action (claimAssignment, releaseAssignment,
  completeAssignment, cancelAssignment, reopenAssignment), which the editor groups may call and which writes the Assignment, its
  event, the event's metadata and the newsroom summary on the server. A claim another assignee still holds is refused before
  anything is asked. The operator lane (IAM) keeps writing the rows directly, because those mutations are for editor groups
  only.

  Background:
    Given an Assignment "assignment-7" in the "research" queue with status "claimed"

  Scenario: An editor completes an Assignment through completeAssignment
    When a signed-in editor runs the assignment command "papyrus assignments complete --assignment assignment-7 --note done"
    Then the assignment command succeeds
    And the data API was asked "completeAssignment" for "assignment-7" with the note "done"
    And no raw "updateAssignment", "createAssignmentEvent" or "createModelAttachment" mutation was sent
    And the assignment command prints that "complete" moved "assignment-7" from "claimed" to "completed"

  Scenario Outline: Every status command on the signed-in lane uses its own mutation
    Given the Assignment "assignment-7" has status "<before>"
    When a signed-in editor runs the assignment command "papyrus assignments <action> --assignment assignment-7"
    Then the assignment command succeeds
    And the data API was asked "<mutation>" for "assignment-7"
    And no raw "updateAssignment", "createAssignmentEvent" or "createModelAttachment" mutation was sent
    And the assignment command prints that "<action>" moved "assignment-7" from "<before>" to "<after>"

    Examples:
      | action  | before    | mutation          | after     |
      | claim   | open      | claimAssignment   | claimed   |
      | release | claimed   | releaseAssignment | open      |
      | cancel  | open      | cancelAssignment  | canceled  |
      | reopen  | completed | reopenAssignment  | open      |

  Scenario: An editor's claim carries the assignee and the claim's lifetime
    Given the Assignment "assignment-7" has status "open"
    When a signed-in editor runs the assignment command "papyrus assignments claim --assignment assignment-7 --assignee-key agent-ada --claim-ttl-seconds 3600 --note mine"
    Then the assignment command succeeds
    And the data API was asked "claimAssignment" for "assignment-7" with the note "mine"
    And the claim named assignee key "agent-ada", type "agent", id "agent-ada", a lifetime of 3600 seconds and the actor label "agent-ada"

  Scenario: A claim another assignee still holds is refused before anything is asked
    Given the Assignment "assignment-7" is claimed by "agent-bea" with no expiry
    When a signed-in editor runs the assignment command "papyrus assignments claim --assignment assignment-7 --assignee-key agent-ada"
    Then the assignment command fails saying "Assignment assignment-7 is already claimed by agent-bea."
    And no assignment mutation was sent

  Scenario: The server's refusal reaches the editor in plain words
    Given the data API refuses with "Cannot complete canceled assignment assignment-7."
    When a signed-in editor runs the assignment command "papyrus assignments complete --assignment assignment-7"
    Then the assignment command fails saying "Cannot complete canceled assignment assignment-7."

  Scenario: The operator lane writes the Assignment and its event directly
    When an operator on the IAM lane runs the assignment command "papyrus assignments complete --assignment assignment-7"
    Then the assignment command succeeds
    And no "completeAssignment" mutation was sent
    And the Assignment "assignment-7" was written with status "completed"
    And an AssignmentEvent "complete" from "claimed" to "completed" was written for "assignment-7"
