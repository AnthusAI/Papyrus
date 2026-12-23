@backend @router-feedback-actor-kind
Feature: The router sends the Cyclotron the votes a person or an agent cast, decided by the recorded actor kind
  The router sends each editor's vote on a delivered Reference back to the Cyclotron as a label. Whether a vote is an editor's comes from the
  actor kind recorded on the Reference with the vote, never from the display name in "updated by": a name like "Papyrus content CLI" or
  "Ryan via an E2E agent" says nothing about who decided. A person's own vote counts, and so does an agent's, with or without a named person's
  recorded instruction (Papyrus is agent-first: an agent's label is not set aside for being an agent's). The record keeps the actor kind truthful. A Cyclotron or rule acceptance never goes. A vote with no recorded actor
  kind is left out and counted as unclassified in the pass's result, so it is never hidden. The Cyclotron is a fake in these scenarios.

  Scenario: A person's vote is sent whatever name is on it
    Given a delivered Reference accepted by "Papyrus content CLI" with the recorded actor kind "human"
    When the router sends feedback
    Then 1 vote is sent and 0 are unclassified

  Scenario: An agent's own vote is sent too
    Given a delivered Reference accepted by "ChatGPT" with the recorded actor kind "agent"
    When the router sends feedback
    Then 1 vote is sent and 0 are unclassified

  Scenario: A Cyclotron acceptance is not sent
    Given a delivered Reference accepted by "auto:cyclotron" with the recorded actor kind "cyclotron"
    When the router sends feedback
    Then 0 votes are sent and 0 are unclassified

  Scenario: An agent's vote on a named person's recorded instruction is sent as that person
    Given a delivered Reference accepted by the agent "Claude" on the recorded instruction of "user:sub-9"
    When the router sends feedback
    Then 1 vote is sent and 0 are unclassified
    And the vote's reviewer is "user:sub-9"

  Scenario: A vote with no recorded actor kind is left out and counted
    Given a delivered Reference accepted by "Ryan via TI-c46828 E2E agent" with no recorded actor kind
    When the router sends feedback
    Then 0 votes are sent and 1 is unclassified
