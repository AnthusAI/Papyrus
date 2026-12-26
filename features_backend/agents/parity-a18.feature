Feature: The assignment reads an agent makes run on the caller's own sign-in from both surfaces
  Listing the research packets no Assignment owns, and building the context pack an agent reads for a Story, need no AWS login. Each runs the function it always ran on the
  caller's own client, from the command line and from the papyrus tool, and the two answers are the same.

  Scenario: The command line and the tool answer the same for the orphan research packets
    Given a site with two research packets of which one has no Assignment
    When the A18 orphan research packets verb runs from the command line and from the tool
    Then both answers list only the packet no Assignment owns

  Scenario: An agent's call is recorded under the person it works for
    Given a site with two research packets of which one has no Assignment
    When an agent working for a person runs the A18 orphan research packets verb
    Then the A18 audit record names the person and the agent

  Scenario: The context pack takes its profile as a context profile on the tool
    Given a site that builds a context pack
    When an editor asks the tool for the context pack with the context profile "copywriter"
    Then the pack is built for the profile "copywriter" with that editor's client
    And a hosted call that gives the flag profile is refused

  Scenario: The four verbs that cannot run on the caller's token stay command-line only
    Then the A18 ledger holds exactly the four verbs that were not moved
