Feature: A source that already has a Story is not given a second one
  A Board decision the TTAB monitor found, or any Reference an editor starts a Story from, becomes one Story. Two runs for one decision (a retry, a deferred
  item that was also run by hand) could make two, because the only guard was a sentence in an agent's prompt. The check is now in code, at each path that creates
  a Story from a source: it reads the Stories based on the Reference and refuses, naming the Story that is already there, before anything is created. The one way
  to ask for another is a variation: the id of an offered or accepted StoryVariation of the Story that holds the source, since a different take is an alternative
  of the first Story and not a second one.

  Background:
    Given a Reference "ref-opinion" and a Story "story-1" based on it

  Scenario: Making a Story from a source that has one is refused, naming it
    When a Story is made from the Reference "ref-opinion"
    Then it is refused saying the source already has a Story and naming "story-1"
    And no new Story exists

  Scenario: The agent's create tool refuses it too, before creating anything
    When the agent's tool creates a Story based on "ref-opinion"
    Then it is refused saying the source already has a Story and naming "story-1"
    And no new Story exists

  Scenario: The Create Story action asked for again still needs a variation
    When the editor asks for the Story from "ref-opinion" again
    Then it is refused saying the source already has a Story and naming "story-1"

  Scenario: A source nobody has used is made into a Story as before
    Given a second Reference "ref-other" that no Story is based on
    When the agent's tool creates a Story based on "ref-other"
    Then a new Story exists based on "ref-other"

  Scenario: An offered variation of the existing Story lets another Story be made
    Given "story-1" has an offered variation "variation-a"
    When the agent's tool asks for a Story based on "ref-opinion" through the variation "variation-a"
    Then a new Story exists based on "ref-opinion"

  Scenario: A variation that does not belong to the Story holding the source is refused
    When the agent's tool asks for a Story based on "ref-opinion" through the variation "variation-nobody-offered"
    Then it is refused saying the variation is not a variation of "story-1"
    And no new Story exists

  Scenario: A rejected variation does not open the way
    Given "story-1" has a rejected variation "variation-r"
    When the agent's tool asks for a Story based on "ref-opinion" through the variation "variation-r"
    Then it is refused saying the variation is not a variation of "story-1"
