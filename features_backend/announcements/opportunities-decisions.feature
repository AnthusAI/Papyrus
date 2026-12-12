Feature: Retain a private Opportunities inbox decision
  One logical conversation has one first decision per site.
  A second search or an edited target must not silently undo that decision.

  Background:
    Given a dedicated site has an existing connected X account and a search cap for one page

  Scenario: Reopening a saved contribution reads IDs and editor copy but no provider data
    When an editor records a sourced contribution against a ranked X target
    Then the saved decision reopens with the source, exact target, and editor draft
    And recording and reopening required no X calls

  Scenario: A dismissal survives rediscovery and does not affect another site
    When the first site dismisses a conversation and later sees a different target in it
    Then the first decision survives and the other site can save the conversation
    And recording and reopening required no X calls

  Scenario: A retried save confirms the committed decision rather than reporting a conflict
    When the save commits but the editor loses the response and retries the same decision
    Then the retry confirms the original decision and its timestamp without updating it
    And recording and reopening required no X calls

  Scenario: An editor ranks a verified capture and saves the exact suggested target
    Given a newsroom editor briefs an accepted Reference for the search
    When the editor searches and saves the suggested contribution
    Then the inbox reopens the same decision without searching X again
    And substituting another target or Reference does not record a decision

  Scenario: A dismissed result is not suggested again at the same site
    Given a newsroom editor briefs an accepted Reference for the search
    When the editor dismisses its suggestion and runs the search again
    Then the next search has no suggestion for the dismissed conversation

  Scenario: A Reference outside the site cannot be used for a search
    Given a newsroom editor briefs an accepted Reference for the search
    When the editor searches with a Reference from another site
    Then the newsroom refuses before contacting X
