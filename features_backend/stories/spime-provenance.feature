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

  Scenario: An agent records a private checklist finding
    Given an authenticated story editing agent with a current draft
    When the agent tries to sign the checklist as a person and then posts its declared finding
    Then only the declared agent finding is recorded in the story's private history

  Scenario: An agent requests a publishing decision
    Given an authenticated story editing agent with a current draft
    When the agent requests a gated publication with its declared tool identity
    Then the private request keeps the tool identity and the version stays unpublished
