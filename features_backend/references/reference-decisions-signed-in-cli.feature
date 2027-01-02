Feature: A signed-in CLI session decides References as that person
  The signed-in lane of the papyrus CLI is an editor's or admin's own session, even when an agent runs the commands. Approving, rejecting,
  rating and clearing a rating therefore go through the person's direct routes, which record the person with a note on how the decision
  arrived ("via cli (Claude)"). The routes that take an agent's own decision belong to the hosted MCP agent client only, and the site keeps
  refusing a CLI session there; the CLI never asks for them on the signed-in lane.

  Scenario: An agent in a signed-in session approves a Reference as the person
    Given an editor signed in to a site with a pending Reference, run by the agent "Claude"
    When the signed-in session approves the Reference
    Then the site was sent the person's own approval, naming "Claude" for the via note
    And the site was not sent the agent route
    And the Reference is accepted

  Scenario: An agent in a signed-in session rates a Reference as the person
    Given an editor signed in to a site with an accepted Reference, run by the agent "Claude"
    When the signed-in session rates the Reference 4 stars
    Then the site was sent the person's own rating of 4 stars, naming "Claude" for the via note
    And the site was not sent the agent route

  Scenario: A person running the CLI by hand adds no agent name to the note
    Given an editor signed in to a site with a pending Reference, run by the person
    When the signed-in session approves the Reference
    Then the site was sent the person's own approval, naming nobody for the via note

  Scenario: Clearing a rating on the signed-in lane sends no stars through the person's route
    Given an editor signed in to a site with an accepted Reference, run by the agent "Claude"
    When the signed-in session clears the Reference's rating
    Then the site was sent the person's own rating with no stars

  Scenario: The hosted agent client keeps the agent routes
    Given the hosted agent client on a site with a pending Reference
    When the hosted agent client approves the Reference
    Then the site was sent the agent route

  Scenario Outline: An agent on the hosted tools records whose instruction it followed
    Given the hosted agent client on a site with a pending Reference
    When the hosted agent runs "<command>" on the Reference for "Ada Editor", who said "Sort the obvious ones."
    Then the site was sent the agent route "<route>" with the instruction of "Ada Editor", their words "Sort the obvious ones." and the agent "Claude"

    Examples:
      | command                                          | route                |
      | references approve --note 'Core topic'           | AgentReviewReference |
      | references reject --note 'Off topic'             | AgentReviewReference |
      | references set-rating --stars 4                  | AgentReferenceStars  |

  Scenario: The instruction is an optional record, never a condition
    Given the hosted agent client on a site with a pending Reference
    When the hosted agent client approves the Reference
    Then the site was sent the agent route
    And nothing about an instruction was sent

  Scenario: An agent in a signed-in session records the instruction beside the person's own decision
    Given an editor signed in to a site with a pending Reference, run by the agent "Claude"
    When the signed-in session approves the Reference for "Ada Editor", who said "Accept it."
    Then the site was sent the person's own approval, naming "Claude" for the via note
    And the instruction of "Ada Editor", their words "Accept it.", went with it
