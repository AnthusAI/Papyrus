Feature: An agent closes the checklist steps it did, under the checklist's own rules
  Distinctive Mark's newsroom runs every checklist step before the publish request without a person. A procedure's agent that associates a Story with Concepts,
  adds related content or reviews it for AI readers, search and social previews closes that step itself, by name, with the findings note the step needs. The
  rules do not move: the review of readers is closed only by a named person, a step the records prove (the fact check) is closed by its records and never by
  hand, and an agent never skips, marks not applicable or reopens a step. The agent can first run the lens checks that code can run, without the network.

  Background:
    Given a Story in copywriting with its checklist open

  Scenario: An agent closes a step it did, with its findings, by name
    When the agent "Ruling finisher" completes the step "concepts" with the note "Tagged trademark-law; left out a broader concept as too general."
    Then the step "concepts" is done and was closed by the agent "Ruling finisher"

  Scenario: A step that needs findings is refused without them
    When the agent "Ruling finisher" completes the step "review_search" with the note ""
    Then the change is refused saying it needs a short findings note

  Scenario: The review of readers is left to a person
    When the agent "Ruling finisher" completes the step "review_people" with the note "Read it."
    Then the change is refused saying it needs a person's recorded instruction
    And the step "review_people" is still open

  Scenario: A step the records prove cannot be closed by hand
    When the agent "Ruling finisher" completes the step "fact_check" with the note "Looks right."
    Then the change is refused saying it cannot be marked done by hand

  Scenario: The lens checks report their findings and what blocks a step
    When the agent runs the lens checks
    Then the lens findings are returned with their counts and problems
