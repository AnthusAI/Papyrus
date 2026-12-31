Feature: The papyrus tool names the view that draws its result
  A host that renders MCP Apps draws a result in one of the views the app serves (story, reference, queue, upload). The server only names the view and the commands the site runs; the
  text and the structured content of a result are the command's own answer and do not change. A host that cannot render Apps gets that answer as text. Nothing a view sends is
  a command the grammar does not have, so a person who clicks in a view does what the same command typed in chat would do.

  Scenario: The queue result names its view
    Given an editor connected to a site with MCP
    And the site answers Today with one review waiting for a person
    When the editor runs "today" on papyrus
    Then the result's text and structured content are what the command prints for "today"
    And the result names the view "queue"

  Scenario: Listing reviews names the queue too
    Given an editor connected to a site with MCP
    And the site lists no open reviews on the Story
    When the editor runs "reviews list --subject-type story --subject-id story-1 --state open" on papyrus
    Then the result names the view "queue"

  Scenario: Listing the site's open reviews needs no subject
    Given an editor connected to a site with MCP
    And the site lists no open reviews on the Story
    When the editor runs "reviews list --state open" on papyrus
    Then the result names the view "queue"

  Scenario: A host without Apps gets the same answer as text
    Given an editor connected to a site with MCP
    And the site answers Today with one review waiting for a person
    When the editor runs "today" on papyrus
    Then the text result lists the review that needs a person
    And no field of the answer depends on a view

  Scenario: A review row carries the revision the answer must quote
    Given the site's Today lists an open review whose last change was "2026-12-07T10:00:00Z"
    Then Today's waiting row for the review carries the revision "2026-12-07T10:00:00Z"

  Scenario: A site that does not serve a command does not offer it, and refuses it if it is sent anyway
    Given an editor connected to a tenant-scoped site without a single-publication declaration
    And the site answers Today with one review waiting for a person
    When the editor runs "today" on papyrus
    Then the view commands do not include "reviews answer"
    And a "reviews answer" call sent anyway is refused by the server

  Scenario: Drafts in progress cover every in-progress stage
    When the view checks run
    Then the queue reads one stories list for each in-progress stage

  Scenario: Every command a view can send is real
    When the view checks run
    Then each command a view exports parses through the grammar
    And each view named by a verb has a file, and each file is named by a verb
    And the commands the server offers are the commands the views export
