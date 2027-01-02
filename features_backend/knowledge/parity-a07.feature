Feature: The section seed and doctrine verbs run on the caller's own sign-in from both surfaces
  Importing a section seed, importing the publication's mission and policy, and updating the mission or policy steer every agent, so each is for the site's admin group.
  The command line and the hosted papyrus tools run the same function on the caller's own client, with no AWS call, and the record of the call names the person and the agent.

  Scenario: An admin imports a section seed from the hosted tools and again, with nothing new
    Given a fake site with no sections and AWS poisoned
    When an admin person runs "knowledge sections import-from-file" with the seed text
    And an admin person runs "knowledge sections import-from-file" with the seed text
    Then the first answer reports one section created
    And the second answer reports one section already present

  Scenario: The command line and the hosted tools give the same answer
    Given a fake site with no sections and AWS poisoned
    When an admin person runs "knowledge doctrine import-from-file" from the command line with a seed file
    And an admin person runs "knowledge doctrine import-from-file" on the hosted tools with the seed text on another fake site
    Then both answers are the same apart from the run name

  Scenario Outline: An editor is refused with one plain message
    Given a fake site with no sections and AWS poisoned
    When an editor person runs "<words>"
    Then the A07 call is refused as for the admin group
    And nothing was written to the fake site

    Examples:
      | words                                 |
      | knowledge sections import-from-file   |
      | knowledge doctrine import-from-file   |
      | knowledge doctrine update             |

  Scenario: An agent's doctrine update is recorded with the person and the instruction
    Given a fake site with no sections and AWS poisoned
    When an agent of an admin person updates the mission quoting an instruction
    Then the record names the person, the agent and the instruction
