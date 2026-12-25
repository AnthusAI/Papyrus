Feature: A Story draft in the site's layout
  While an editor and an agent work on a Story, the draft can be shown beside the chat as the site draws it. The article is made by the site's own projector from one
  saved version, published or not, and nothing is written to draw it. The result carries the article's markup, the site's stylesheet addresses, the title, the version
  and the view that draws it; a host that cannot draw the view gets the same answer as text. Only the site's staff can ask, and only for the site's own Stories.

  Background:
    Given an editor connected to a site with MCP
    And a Story with a saved draft version 3 that is not published

  Scenario: The preview is the saved version, drawn by the site's projector
    When a staff member's agent runs the command "stories preview show <id>"
    Then the result holds the article markup of version 3
    And the markup equals what the projector draws for that version
    And the result names the site's stylesheets and the view "preview"
    And nothing was written to the site's store

  Scenario: The preview has no page actions
    When the agent runs the command "stories preview show <id>"
    Then the markup has no page actions

  Scenario: An earlier version
    When the agent runs the command "stories preview show <id> --version 2"
    Then the markup is version 2's

  Scenario: A reader cannot preview a draft
    Given a signed-in reader
    When the command "stories preview show <id>" is called
    Then it is refused as forbidden and no markup is returned

  Scenario: Another site's Story
    Given a Story that belongs to a different site
    When a staff member of this site runs "stories preview show" with its id
    Then the call is answered not_found
    And nothing was drawn

  Scenario: The draft redraws after a revision
    Given the preview of a Story is open in the panel
    When the agent saves a revision and runs the command "stories preview show <id>" again
    Then the result holds the new version number and the new text

  Scenario: A host without Apps
    Given a host that does not render MCP Apps
    When the agent runs the command "stories preview show <id>"
    Then the text result gives the title, the version and the Story's console address

  Scenario: The same command on the command line
    When the command "papyrus stories preview show <id>" runs on the command line
    Then it prints the title and version
    And with "--full" it prints the same markup the MCP result holds

  # The address a draft is shared at before it is published: the Story's id address, served as a DRAFT. A site that addresses Stories by slug has none.
  Scenario: A Story that is already live gives its public address and no preview
    When the agent runs the command "stories preview link <id>"
    Then the preview link has the state "published" and the address "https://news.example/essays/fords/"
    And the preview link note distinguishes the live address from an exact editorial review
    And nothing was written to the site's store

  Scenario: A reader cannot ask for a preview link
    Given a signed-in reader
    When the command "stories preview link <id>" is called
    Then it is refused as forbidden and no markup is returned

  Scenario: An exact pending version gets an editorial link, never the live address
    When the agent runs the command "stories preview link <id> --version 3"
    Then the pending link is pinned to draft version 3 on the publication
    And nothing was written to the site's store

  Scenario: The CLI accepts the same exact revision flag
    When the command "papyrus stories preview link <id> --version 3" runs on the command line
    Then it prints the same editorial link as MCP

  Scenario: The pending form never falls back to the live page for a published revision
    When the agent runs the command "stories preview link <id> --version 1"
    Then the preview link is refused and no address is returned
