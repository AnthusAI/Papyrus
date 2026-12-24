Feature: A later edit against a learned rule proposes narrowing it
  A learned rule is held to the same evidence that created it. When people change drafts that were written under an accepted rule, in a way that undoes what the rule asked for, the learner
  proposes narrowing the rule, or retiring it, with those edits as evidence. There is one proposal for a rule: another contradicting edit strengthens it instead of opening a second.
  Nothing is narrowed until an admin accepts the proposal; accepting it replaces the rule in one new version of the writing guidelines, so the next draft reads the narrower rule and not both.

  Background:
    Given a site with no learned rules
    And a rule is proposed for X with the evidence "delivery-1" and "delivery-2"
    And an admin accepts the rule

  Scenario: An edit that undoes the rule proposes narrowing it, and nothing changes until an admin accepts
    Given people changed 1 draft written under the rule in a way that undoes it
    When the learner reviews the accepted rules and says to narrow it to "Open with the verb for events."
    Then there is 1 proposal to narrow the rule, resting on 1 edit
    And a draft for X still reads the original rule

  Scenario: A later contradiction strengthens the same proposal
    Given people changed 1 draft written under the rule in a way that undoes it
    And the learner reviews the accepted rules and says to narrow it to "Open with the verb for events."
    And people changed 1 more draft written under the rule in a way that undoes it
    When the learner reviews the accepted rules and says to narrow it to "Open with the verb for events."
    Then there is 1 proposal to narrow the rule, resting on 2 edits

  Scenario: Accepting the narrowing changes the next draft
    Given people changed 1 draft written under the rule in a way that undoes it
    And the learner reviews the accepted rules and says to narrow it to "Open with the verb for events."
    When an admin accepts the proposal to narrow the rule
    Then a draft for X reads "Open with the verb for events." and not the original rule
    And the writing guidelines have 3 versions

  Scenario: Changes that are about something else propose nothing
    Given people changed 1 draft written under the rule in a way that has nothing to do with it
    When the learner reviews the accepted rules and finds no contradiction
    Then there are 0 proposals to change the rule
