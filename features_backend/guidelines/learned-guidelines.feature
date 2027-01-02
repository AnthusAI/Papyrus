Feature: A learned rule has no effect until an admin accepts it
  The announce drafter can learn a rule from what people changed in earlier posts. A learned rule is a record of its own, kept in an admin-only site document, with the Deliveries
  that show it and any that argue against it. It is proposed, and then an admin accepts it, rejects it, or later retires it. The drafter reads only accepted rules, so a proposed,
  rejected or retired rule changes nothing. A rule is only ever guidance or a warning in the drafter's prompt: it is never a check that refuses a post, so it can never loosen a floor.
  Accepting writes the rule into the writing guidelines as a new version, and retiring writes another without it: the drafter reads the guidelines and nothing else, so a rule never counts twice.
  An admin's rejection is remembered: the same words are not proposed again unless Deliveries not seen before show them.

  Background:
    Given a site with no learned rules

  Scenario: A proposed rule carries its evidence and the drafter does not read it
    When a rule is proposed for X with the evidence "delivery-1" and "delivery-2"
    Then the site has 1 proposed learned rule that names those two Deliveries
    And a draft for X reads no learned rules

  Scenario: An accepted rule reaches drafts for its channel and stops when it is retired
    Given a rule is proposed for X with the evidence "delivery-1" and "delivery-2"
    When an admin accepts the rule
    Then a draft for X reads that rule
    And a draft for LinkedIn reads no learned rules
    When an admin retires the rule
    Then a draft for X reads no learned rules
    And the writing guidelines have 3 versions

  Scenario: A rejected rule is remembered
    Given a rule is proposed for X with the evidence "delivery-1" and "delivery-2"
    And an admin rejects the rule
    When the same rule is proposed again with the evidence "delivery-2"
    Then the proposal is refused because no new Delivery shows it
    When the same rule is proposed again with the evidence "delivery-2" and "delivery-3"
    Then the site has 1 proposed learned rule that names 3 Deliveries

  Scenario: A learned rule is never a check that refuses a post
    When a rule is proposed for X with the severity "error"
    Then the proposal is refused because a learned rule is never a check

  Scenario: One edit with no stated reason proposes no rule
    Given a person changed one X post and gave no reason
    When the learner runs
    Then the learner proposed 0 rules and asked the model nothing

  Scenario: Two edits that agree propose a rule, with the approved posts it would have changed shown against it
    Given a person changed two X posts the same way
    And 3 approved posts were sent unchanged
    And the model proposes "Open with what changed." from both edits and says it would have changed 1 approved post
    When the learner runs
    Then the learner proposed 1 rules
    And the proposed rule names 2 edits for it and 1 approved post against it

  Scenario: A rule that more approved posts argue against than edits support is not proposed
    Given a person changed two X posts the same way
    And 3 approved posts were sent unchanged
    And the model proposes "Open with what changed." from both edits and says it would have changed 3 approved posts
    When the learner runs
    Then the learner proposed 0 rules and left it out because 3 approved posts argue against it
