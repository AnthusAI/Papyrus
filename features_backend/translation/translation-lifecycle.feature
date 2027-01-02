Feature: The Translation lifecycle is data, and every language of a Story is in exactly one state
  A published Story in a site with other languages has one translation for each language, and each translation is in exactly one of five states: wanted, translating,
  ready, published or stale. The run keeps a finer state on its request; the lifecycle says what each of those means. A source edit makes the translation stale and wakes
  the translator for the changed blocks only, a block a person corrected is pinned until its English changes (translation-correction.feature), and no translation is held
  or failed: the translator agent revises against the checks until it declares the translation done, and a run that reaches its budget waits and resumes, so it is still
  translating. Every other language, and every other Story, goes on. The states are read with one point read for each language, never by listing a table.

  Background:
    Given a published Story "slow-water" at version 2 that the site publishes in "es", "zh" and "fr"

  Scenario: A publish wants one translation for each language
    When the site wants a translation of "slow-water" in "es", "zh" and "fr"
    Then "slow-water" is "wanted" in "es", "zh" and "fr"

  Scenario: Every language has exactly one state
    Given the translation of "slow-water" into "es" is saved
    And the translation of "slow-water" into "zh" is waiting for budget with the reason "the run's cost reached its budget"
    And no translation of "slow-water" into "fr" was ever requested
    When the states of "slow-water" are read
    Then the "es" translation is "ready"
    And the "zh" translation is "translating"
    And the "zh" translation's reason is "the run's cost reached its budget"
    And the "fr" translation is "wanted"
    And each of the 3 languages has exactly one state

  Scenario Outline: Each state of the run means one lifecycle state
    Given the request for "es" is in the run state "<run>"
    When the states of "slow-water" are read
    Then the "es" translation is "<lifecycle>"

    Examples:
      | run       | lifecycle   |
      | wanted    | wanted      |
      | failed    | wanted      |
      | stopped   | wanted      |
      | started   | translating |
      | waiting   | translating |
      | saved     | ready       |
      | unchanged | ready       |
      | published | published   |

  Scenario: A source edit makes the translation stale
    Given the translation of "slow-water" into "es" is published for source version 1
    When the states of "slow-water" are read
    Then the "es" translation is "stale"

  Scenario: A translation made for the current source is not stale
    Given the translation of "slow-water" into "es" is published for source version 2
    When the states of "slow-water" are read
    Then the "es" translation is "published"

  Scenario: A translation that waits for budget blocks no other translation
    Given the translation of "slow-water" into "es" is waiting for budget with the reason "the run's cost reached its budget"
    And the translation of "slow-water" into "zh" is saved
    When the states of "slow-water" are read
    Then the "es" translation is "translating"
    And the "zh" translation is "ready"
    And the lifecycle has no stage for a held translation

  Scenario: A request an older release left held is not a state the lifecycle knows
    Given the request for "es" is in the run state "held"
    When the states of "slow-water" are read
    Then the read is refused saying "which the lifecycle does not know"

  Scenario: The states are read by point reads only
    Given the translation of "slow-water" into "es" is saved
    When the states of "slow-water" are read
    Then the site made exactly 3 point reads and listed no table

  Scenario: A request in a state the lifecycle does not know is refused, not guessed
    Given the request for "es" is in the run state "paused"
    When the states of "slow-water" are read
    Then the read is refused saying "which the lifecycle does not know"
