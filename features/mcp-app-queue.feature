Feature: The newsroom queue as a view
  An editor asks "what needs me?" and the newsroom queue opens beside the chat, where reviews are answered in place. The queue is one view of the Papyrus app, which
  also draws the Story and the Reference. The server only names the view; the host decides whether it opens beside the chat, and where it does not, the same
  answer arrives as text. A click in the queue is recorded like the same command typed in chat.

  Scenario: The queue result names its view
    Given a site has MCP Apps on
    When a staff member's agent runs "today" on the papyrus tool
    Then the result's text and structured content are what the command line prints for "papyrus today"
    And the result names the view "queue"

  Scenario: A host without Apps gets the same answer as text
    Given a host that does not render MCP Apps
    When the agent runs "today"
    Then the text result lists what needs a person
    And nothing in the result depends on a view

  Scenario: The queue opens beside the chat where the host offers it
    Given a host that offers the fullscreen display mode
    When the queue view starts
    Then it has declared inline and fullscreen
    And its resource does not force fullscreen
    And it shows an expand button that asks for fullscreen from a click

  Scenario: Drafts in progress include every in-progress stage
    Given a Story in the reporting stage and a Story in the copywriting stage
    When the queue is drawn
    Then both Stories appear under drafts in progress, newest first

  Scenario: The queue stays in the conversation where the host does not
    Given a host that offers only the inline display mode
    When the queue view starts
    Then it draws the compact layout
    And it shows no expand button

  Scenario: An editor answers a review from the queue
    Given the queue shows an open review request on a Story
    When the editor chooses Accept with the feedback "Ready"
    Then "reviews answer" is sent on papyrus_write with the review's revision
    And the queue shows the review as answered
    And the agent is told which review was answered and how

  Scenario: A review changed since the queue was drawn
    Given someone else answered the review after the queue was drawn
    When the editor chooses Accept
    Then the write is refused as stale
    And the queue refreshes and says the review changed

  Scenario: A publish approval is never answered from a view
    Given the queue shows a review raised by the publish gate
    Then the row has no answer control

  Scenario: A site that does not serve a command draws no button for it
    Given a site whose commands do not include "reviews answer"
    When the queue is drawn
    Then no answer control appears
    And a "reviews answer" call sent anyway is refused by the server

  Scenario: Every command a view can send is real
    When the view checks run
    Then each command line exported by a view parses through the grammar
    And each view named by a verb has a file, and each file is named by a verb
