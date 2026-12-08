Feature: A story revision identifies the editor that made it
  Readers can identify the tool that made a change. The newsroom binds its declaration to the signed-in account.

  Editors need to know who changed a story even when a tool saves the revision. A saved draft
  keeps the agent's execution context and records which model details the provider disclosed.

  Scenario: An interactive AI saves a draft with an undisclosed model version
    Given an authenticated story editing agent with a current draft
    When the agent saves a revision declaring its product and unavailable model version
    Then the draft and its private history entry are written together with the agent provenance
    And the delegated person comes from the signed-in account

  Scenario: A tool caller attempts to supply someone else's identity
    Given an authenticated story editing agent with a current draft
    When the agent supplies a human identity in its revision declaration
    Then the editor refuses the declaration before saving the draft
