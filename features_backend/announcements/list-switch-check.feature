Feature: Switching a weekly list to an issue Story is checked first, over the command line and the MCP tools
  A weekly list that keeps its issue as the Delivery's words can be switched to an issue Story. Before anyone saves that setting, `papyrus announcements lists switch-check` (the
  announcements_lists_switch_check tool) shows what the switch would produce for the current period and what stops it, and writes nothing. When the list is switched, the first run makes
  the period's issue Story from the Delivery that already exists: its words, its owners and pins and the removals people made all come with it, so nothing a person wrote or removed is lost.

  Background:
    Given a weekly list whose working document is the "delivery"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
      | slow-water  | 4     |
    And the assembler runs
    And the editor "ada" rewrites the issue slot of "tide-tables" as "My own words about the tides."
    And the editor "ada" removes "slow-water" saying "off topic this week"

  Scenario: The dry run says what the Story would adopt and writes nothing
    When the switch to an issue Story of type "roundup_issue" is checked
    Then the check says nothing stops the switch
    And the check says the Story would adopt 1 entry, 1 block a person pinned and 1 removal by a person
    And the check wrote nothing

  Scenario: A period that already went blocks the switch
    Given the period's issue has been sent
    When the switch to an issue Story of type "roundup_issue" is checked
    Then the check says the switch is blocked because "issue_went"

  Scenario: A type that is not a Story type is refused in words
    When the switch to an issue Story of type "Round-up" is checked
    Then the check says the switch is blocked because "settings_refused"

  Scenario: After the switch the first run adopts the Delivery and loses nothing
    When the list is switched to an issue Story of type "roundup_issue"
    And the assembler runs
    Then the working document holds "tide-tables"
    And the working document does not hold "slow-water"
    And the working document slot of "tide-tables" still reads "My own words about the tides." and is pinned
    And the working document records that "ada" removed "slow-water" because "off topic this week"
    And the email Delivery says "My own words about the tides."

  Scenario: The check is a row of the operation table for the command line and the MCP tools
    Then the operation table has "announcements_lists_switch_check" as a read from the observe rung
