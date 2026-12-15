Feature: An agent signed in as an editor finishes a Story by itself
  Ryan, 2026-12-15: "an agent can rate and publish a story end to end with no person in the loop." An agent that works in an editor's sign-in can do
  whatever that editor can, on the command line and on the hosted tools: nothing refuses it for being an agent. The one limit is an unattended scheduled run, which stays
  under the site's agent policy. This feature covers the steps after rating and publishing: the research packet, the Concept structure, rejected links.

  Scenario: An agent in an editor's session puts a finished research packet on its Story
    Given an Assignment of research on a Story
    When an agent in an editor's session applies the research packet to the Assignment
    Then the packet is applied through the Assignment's own handler with the agent's name
    And a packet for an Assignment of another Story is refused

  Scenario: An agent in an editor's session merges a duplicate Concept and changes a Concept's kind
    Given two Concepts that are one thing
    When an agent in an editor's session merges the duplicate into the one that stays
    And an agent in an editor's session changes a Concept's kind
    Then both run as the site's function and record the editor's decision

  Scenario: A rejected link comes back only when the editor says reinstate
    Given a Story link that a person rejected
    When an agent in an editor's session links the Stories again
    Then the link stays rejected and the answer says to pass reinstate
    When an agent in an editor's session links the Stories again with reinstate
    Then the link is accepted again and the answer says it was reinstated
