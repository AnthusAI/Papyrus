@backend @topics-joined-to-stories
Feature: Topics joined to Stories
  Each topic of a stored analysis shows the Stories linked to its member References (a Story consulting, citing or built on a Reference), and `topics list --uncovered` lists the topics
  with none. It reads the links of the topic's members only and calls no model.

  Scenario: Topics we have not covered
    Given topic A has members linked to a Story and topic B has none
    When an agent calls "topics list --uncovered"
    Then only topic B is returned, with its representative References

  Scenario: New evidence for a Story on the board
    Given a topic with a linked Story and two members dated after the Story's last version
    When the topic is shown
    Then those two are listed as new evidence with a link to the Story

  Scenario: A spiked Story still counts as covered
    Given a topic whose only linked Story was spiked
    When the topic is shown
    Then the topic shows the Story and its stage, and is not listed as uncovered

  Scenario: The reads grow with the topic's members
    Given topic A has members linked to a Story and topic B has none
    When an agent calls "topics list --uncovered"
    Then the links were read for the sampled members only, in batches
