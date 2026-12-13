Feature: The site's gated write door checks an agent's record write before it is made
  The procedure runner's role may call every field of a site's API, so a tool that forgot to ask the gate could write around it. The site's gated write door reads the site's
  live agent policy, asks the one gate for every operation the write is made under, and makes the write only when all are allowed. The answer carries the policy version the run
  was decided under and the live one the gate used, so a demotion applies at once. The agent policy itself is never written through the door, at any rung. The runner does not
  send its writes to the door yet, and its role is not narrowed: those are separate changes.

  Background:
    Given a site whose run "run-1" was decided for "improve" under policy version 5

  Scenario: The gated operation succeeds when the site's policy allows it
    Given the site's live policy sets "improve" to "draft" at version 5
    When a write of an Item is asked of the door under "stories_save_version"
    Then the door made the write
    And the door's answer is "allowed" with policy versions 5 and 5

  Scenario: A write above the rung is not made and the answer says why
    Given the site's live policy sets "improve" to "propose" at version 5
    When a write of an Item is asked of the door under "stories_save_version"
    Then the door made no write
    And the door's answer is "human_required" with policy versions 5 and 5

  Scenario: A demotion after the run started applies to its next write
    Given the site's live policy sets "improve" to "off" at version 9
    When a write of an Item is asked of the door under "stories_save_version"
    Then the door made no write
    And the door's answer is "blocked" with policy versions 9 and 5

  Scenario: At observe the answer is what the run would do
    Given the site's live policy sets "improve" to "observe" at version 5
    When a write of an Item is asked of the door under "stories_save_version"
    Then the door made no write
    And the door's answer is "would_do" with policy versions 5 and 5

  Scenario: The responsibility is the one the site recorded for the run
    Given the site's live policy sets "improve" to "publish_auto" at version 5
    When a run that the site recorded for "announce" asks the door for a write as "improve"
    Then the door refuses with "responsibility_mismatch" and made no write

  Scenario Outline: The agent policy is never written through the door
    Given the site's live policy sets "improve" to "publish_auto" at version 5
    When a write of a "<model>" is asked of the door under "stories_save_version"
    Then the door refuses with "protected_model" and made no write

    Examples:
      | model               |
      | SiteDocument        |
      | SiteDocumentVersion |
