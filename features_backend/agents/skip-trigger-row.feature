Feature: A waiting monitor item can be closed on purpose so it is never started
  A monitor's trigger row that is deferred, refused by the runner (notRunnable) or failed to start will be started again by a later sweep or when a slot
  frees. When a person already dealt with the item another way (ran the procedure for it by hand), starting it again does the work twice. On 2026-12-12
  seventeen TTAB rulings were in that state, and there was no way to close them but to write the table by hand. `papyrus procedures skip-trigger` closes
  one row as skipped, with the reason, who skipped it and under which provenance. A row that started or finished is refused: a run that started ends with
  its own outcome. A dry run changes nothing.

  Background:
    Given the TTAB monitor has trigger rows for four rulings: one deferred, one refused by the runner, one started and one completed

  Scenario: A deferred item is skipped with its reason and who skipped it
    When an agent skips the deferred ruling with the reason "Analyzed by hand-started run run-1"
    Then the row says skipped with that reason
    And the row records who skipped it, when, and the agent's provenance

  Scenario: An item the runner refused is skipped too
    When an agent skips the refused ruling with the reason "Analyzed by hand-started run run-2"
    Then the row says skipped with that reason

  Scenario: A dry run changes nothing
    When an agent dry-runs skipping the deferred ruling
    Then the row still says deferred

  Scenario Outline: A run that started or finished is refused
    When an agent skips the <kind> ruling with the reason "No longer wanted"
    Then the skip is refused saying the row is <status>, not waiting
    And the row still says <status>

    Examples:
      | kind      | status    |
      | started   | started   |
      | completed | completed |

  Scenario: A skip with no reason is refused
    When an agent skips the deferred ruling with no reason
    Then the skip is refused saying it needs a reason

  Scenario: A source with no row is refused
    When an agent skips a ruling the monitor never delivered
    Then the skip is refused saying there is no trigger row
