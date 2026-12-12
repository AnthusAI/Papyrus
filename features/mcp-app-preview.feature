Feature: A Story draft in the site's layout, as a view
  While an editor and an agent work on a Story, the draft is on screen beside the chat as the site draws it. The server answers "stories preview show" with the article's
  markup, the site's stylesheet addresses and the version; the view puts that markup in the page with the site's stylesheets loaded, and draws it again when a new result
  arrives for the Story. What a draft holds never runs in the view, and the view loads from the site's own places only. The server's half of these scenarios, and the
  command line's, is features_backend/mcp/story-preview.feature.

  Scenario: The draft redraws after a revision
    Given the preview of a Story is open in the panel
    When the agent saves a revision and runs "stories preview show <id>" again
    Then the panel shows the new version number and the new text

  Scenario: A script in a draft does not run
    Given a draft whose body contains a script element and an onclick attribute
    When the preview view draws it
    Then no script runs and the attribute is absent from the page

  Scenario: The view loads only the site's own assets
    When the preview resource is read
    Then its resource domains are the site's public origin and the picture preview host
    And it declares no connect domains and no frame domains

  Scenario: The panel shows the version and a way back to the Story
    Given the preview of a Story is open in the panel
    When the editor asks for the draft again from the view
    Then the view draws the version the site answers with
    And a link in the header opens the Story's card, and Back returns to the preview

  Scenario: The preview opens beside the chat where the host offers it
    Given a host that can show the preview beside the chat
    When the preview view starts
    Then it asks for fullscreen only from the expand button's click
    And the preview resource does not force fullscreen
