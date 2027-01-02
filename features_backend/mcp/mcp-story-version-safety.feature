Feature: An agent saves Story drafts without overwriting anyone's work
  An agent writes a Story the way a careful colleague would. When two drafts start from the same version only one can win, a
  version id that was used before cannot be used again, and publishing is unavailable to the agent unless the site can check the
  person's approval and publish in one step. Drafts that carry images wait until their media can be carried forward safely.

  Scenario: Two drafts based on the same Story version compete
    Given a Story has a single current version
    When two drafts are saved against that same expected version
    Then only one becomes the new current version
    And the other is refused without changing the Story

  Scenario: A draft cannot overwrite a previously used version ID
    Given a Story has a single current version
    When another write claims the planned new version ID
    Then the draft is refused without changing the Story

  Scenario: Publishing runs only through the site's gate-aware publish operation
    Given the site has a gate-aware publish operation
    When an agent discovers the site's tools
    Then the only tools are papyrus and papyrus_write
    And publishing on papyrus is refused as a write
    And publishing on papyrus_write reaches the site's publish operation and the site's refusal is passed on

  Scenario: A signed-in editor's agent saves a draft without overwriting a competing version
    Given a Story has a single current version
    When the site's draft operation checks the current version in its transaction
    Then the transaction checks the tenant and revision and refuses an existing new ID

  Scenario: Text the site refuses is an error, never a save that looks as if it worked
    Given an editor connected to a site with MCP
    And the site refuses the text because its page would not render, with two problems
    When the agent saves that text on papyrus_write
    Then the tool call is an error that says nothing was saved
    And it names both problems and the line of each
