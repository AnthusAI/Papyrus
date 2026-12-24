Feature: What the drafter learned can be seen, judged and undone
  An admin can list everything the drafter has learned: the examples people recorded and the rules an admin accepted. Each shows who and when, and how it is doing: of the drafts written under it,
  how many went out as the machine wrote them, how many a person changed, and how many have not gone out. Health is read from the stored Deliveries each time and is never kept. An admin can turn
  an example off, or retire a rule, at any time: retiring saves a new version of the writing guidelines without the rule, so the next draft does not read it, and the history of the rule names
  the guideline version of each decision, so the version before an accept is what undoing it restores.

  Background:
    Given a site with no learned rules
    And a rule is proposed for X with the evidence "delivery-1" and "delivery-2"
    And an admin accepts the rule

  Scenario: Retiring a rule saves a guideline version without it and the next draft does not read it
    When an admin retires the rule
    Then a draft for X reads no learned rules
    And the writing guidelines have 3 versions
    And the rule's history names the guideline versions 2 and 3

  Scenario: Health counts the drafts written under a rule and none before it
    Given 3 drafts were written under the rule: 1 sent unedited, 1 sent after a person changed it and 1 not sent
    And 1 draft was written before the rule was accepted
    When the learned rules are listed
    Then the rule's health is 3 drafts, 1 sent unedited, 1 changed by a person and 1 not sent

  Scenario: A retired rule counts only the drafts written while it was in force
    Given 2 drafts were written under the rule: 2 sent unedited, 0 sent after a person changed it and 0 not sent
    When an admin retires the rule
    And 1 draft was written after the rule was retired
    And the learned rules are listed
    Then the rule's health is 2 drafts, 2 sent unedited, 0 changed by a person and 0 not sent
