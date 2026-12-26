@brand-agnostic
Feature: An admin sees what the announcement drafter learned and switches any rule off
  When a person rewrites an announcement draft, the drafter can learn a rule from it. The learned rules page, reached from the Announcements page, lists what is waiting for a decision,
  the rules and examples the drafter reads now with how its drafts ended under each, and what was switched off or rejected. Every change asks why and keeps who and when. Only an admin
  reads or changes it. These scenarios run on the local preview's seeded rules: no real account, and nothing is written.

  Scenario: The page lists what waits for a decision and the rules in force
    Given I open the learned rules page at 1440 by 1000
    Then the learned rules page lists a rule waiting for a decision
    And the learned rules page lists rules the drafter reads now with how their drafts ended

  Scenario: Switching a rule off asks why first
    Given I open the learned rules page at 1440 by 1000
    When I start to switch off the rule "Write numbers as numerals and say what they count."
    And I confirm without a reason
    Then the learned rules page says "Say why: the reason is kept with who and when."

  Scenario: A rule switched off moves to the switched-off list
    Given I open the learned rules page at 1440 by 1000
    When I switch off the rule "Write numbers as numerals and say what they count." because "Readers prefer words for small numbers"
    Then the learned rules page says "Switched off: the next draft does not read it."
    And the rule "Write numbers as numerals and say what they count." is listed under switched off or rejected

  Scenario: The page fits a phone
    Given I open the learned rules page at 375 by 812
    Then the learned rules page lists a rule waiting for a decision
    And nothing on the learned rules page is wider than the screen
