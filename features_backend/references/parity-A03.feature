@backend @references @parity
Feature: Reference curation runs on the caller's own sign-in from the command line and from the hosted tools
  An editor or an AI agent labels References, removes a label, lists the labels, checks a Reference's Concept links and accepts the pending References that are
  already linked, with `papyrus references ...` or with the papyrus tools. Each of these runs as the signed-in person with no AWS credentials, answers the same
  words on both surfaces, and leaves a record of who acted. Nothing here reaches a real site.

  Scenario: A label is added once and listed the same way from both surfaces
    Given a curation site with an accepted Reference and a category
    When an editor labels the Reference from the hosted tools
    Then one label is written and the command line lists the same label as the hosted tools

  Scenario: A label is removed as the caller
    Given a curation site with an accepted Reference and a label on it
    When an editor removes the label from the hosted tools
    Then the label is deleted from the caller's site

  Scenario: Accepting linked References is capped at three corpora in one call
    Given a curation site with an accepted Reference and a category
    When an editor names four corpora to accept from
    Then the call is refused with a plain message and nothing is accepted

  Scenario: The record of who acted names the person and the agent
    Given a curation site with an accepted Reference and a category
    When an agent labels the Reference for its editor
    Then the record names the editor, the agent and the editor role and holds no argument value
