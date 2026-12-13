Feature: An agent's record write is checked by the site's own gate before it is made
  The procedure runner's role may call every field of a site's API, so a tool that forgot to ask the gate could write around it. An agent's run therefore sends each record
  write to the site's gated write door, which reads the site's live agent policy, asks the one gate for every operation the write is made under, and makes the write only when
  all are allowed. The answer is on the run's record, in names and ids and never in words, with the policy version the run was decided under and the live one the gate used.
  A demotion applies at once. The agent policy itself is never written through the door, at any rung. A write made under no operation is refused, so nothing an agent writes escapes the question. The runner's role is not narrowed yet: that is a separate change.

  Background:
    Given a site whose run "run-1" was decided for "improve" under policy version 5

  Scenario: The gated operation succeeds when the site's policy allows it
    Given the site's live policy sets "improve" to "draft" at version 5
    When the run writes an Item under "stories_save_version" through the door
    Then the site made the write
    And the run's conduct lists the door write of "Item" as made under "stories_save_version" with policy versions 5 and 5

  Scenario: A write above the rung is not made and the run is told why
    Given the site's live policy sets "improve" to "propose" at version 5
    When the run writes an Item under "stories_save_version" through the door
    Then the site made no write
    And the run was refused with the answer "human_required"

  Scenario: A demotion after the run started applies to its next write
    Given the site's live policy sets "improve" to "off" at version 9
    When the run writes an Item under "stories_save_version" through the door
    Then the site made no write
    And the run's conduct lists the door write of "Item" as refused under "stories_save_version" with policy versions 9 and 5

  Scenario: The responsibility is the one the site recorded for the run
    Given the site's live policy sets "improve" to "publish_auto" at version 5
    When a run that the site recorded for "announce" writes an Item through the door as "improve"
    Then the door refuses with "responsibility_mismatch" and the site made no write

  Scenario Outline: The agent policy is never written through the door
    Given the site's live policy sets "improve" to "publish_auto" at version 5
    When the run writes a "<model>" through the door
    Then the door refuses with "protected_model" and the site made no write

    Examples:
      | model               |
      | SiteDocument        |
      | SiteDocumentVersion |

  Scenario: A run record names records and never words
    Given the site's live policy sets "improve" to "draft" at version 5
    When the run writes an Item under "stories_save_version" through the door
    Then the run's conduct holds none of the words that were written

  Scenario: A write made under no operation is refused and nothing is sent
    Given the site's live policy sets "improve" to "publish_auto" at version 5
    When the run writes an Item under no operation
    Then the run is told the write was made under no gated operation
    And the site made no write

  Scenario: The run's own record and the review requests the gate raises need no operation
    Given the site's live policy sets "improve" to "observe" at version 5
    When the run writes a "ReviewRequest" under no operation
    Then the write was the run's own and the door was not asked

  Scenario Outline: The announce agent's records are written only from the rung prepare
    Given a site whose run "run-1" was decided for "announce" under policy version 5
    And the site's live policy sets "announce" to "<rung>" at version 5
    When the run hands a "Delivery" to the door under "<operation>"
    Then the door write was <result>

    Examples:
      | rung    | operation             | result                                   |
      | observe | announcements_compose  | recorded as what the run would do        |
      | propose | announcements_compose  | refused with "human_required"            |
      | prepare | announcements_compose  | made                                     |
      | prepare | announcements_deliver | made                                     |

  Scenario: The engine's stage move after a run is limited by the rung the run was decided under
    Given the site's live policy sets "improve" to "propose" at version 5
    When the engine moves the Story's stage after the run, as the runner does
    Then the site made no write
    And the move was refused with the answer "human_required"
