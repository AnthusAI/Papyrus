Feature: Every agent's run starts from the standard context pack and the site's instructions, and the run names what it read
  At the start of every agent's run one loader gives the procedure its standing memory and nothing else by default: the pack for the section the work sits in (the writing and image
  guidelines, the site's channel rules, the section's core concepts, and what the section and the publication recently published and had accepted), then the agent's rules. The rules are the
  engine's and the definition's: its must-never lines and its own instructions. The site's instructions for the agent are a versioned document and are laid after those rules; a site
  cannot remove, replace or reorder one of them, and a document that tries is refused when it is saved. The pack depends on the section alone, so two agents working in one section are
  given the same pack by the same code. The run record names every guideline and instruction document the run read, by version and content hash, and never keeps their text. A run whose
  context cannot be read does not start: it ends failed with the reason context_unreadable, and nothing is run on a memory the agent was not given.

  Background:
    Given a newsroom with a publication policy, a section "law-policy" and a Story "story-1" in it
    And the site has saved its writing guidelines, its channel rules and the instructions "Name the Story before the link" for the agent "announce"

  Scenario: Two agents in one section are given the same pack
    When the core agents "announce" and "rate" load their context for the section "law-policy"
    Then both were given the same pack, with the same hash
    And the pack's layers are the writing guidelines, the image style, the channel rules, the section's concepts and what the section and the publication recently published and had accepted

  Scenario: The pack follows the Story's section, and work in no section gets the publication's pack
    When the core agent "announce" loads its context for a wake about the Story "story-1"
    Then the context is for the section "law-policy"
    When the core agent "announce" loads its context for a wake that names no Story
    Then the context is for the publication and holds no section layers

  Scenario: The context names every version it read and holds no text
    When the core agent "announce" loads its context for the section "law-policy"
    Then the context names the writing guidelines at version 1 with their content hash
    And the context names the channel rules at version 1 with their content hash
    And the context names the site's instructions for agents at version 1 with their content hash
    And the context names the definition of "announce" with its version and digest
    And the record of the context holds no guideline or instruction text

  Scenario: The site's instruction comes after the base rules
    When the core agent "announce" loads its context for the section "law-policy"
    Then the agent's rules are the definition's must-never lines, then its instructions
    And the system text shows the rules before the site's instruction "Name the Story before the link"
    And the site's instruction is not among the rules

  Scenario Outline: A site's attempt to replace or remove a base rule is refused
    When the site saves agent instructions that carry the field "<field>"
    Then the instructions save is refused with the code "base_rule_removed"
    And the site's instructions for agents stay at version 1

    Examples:
      | field     |
      | mustNever |
      | removes   |
      | replaces  |
      | base      |

  Scenario: A site's instructions for an agent name only agents by id and say something
    When the site saves agent instructions for the agent "Announce Bot" with the text "Be brief"
    Then the instructions save is refused naming the agent
    When the site saves agent instructions for the agent "announce" with no text
    Then the instructions save is refused naming the agent

  Scenario: A site that saved no instructions for an agent is given the base rules alone
    When the core agent "rate" loads its context for the section "law-policy"
    Then the agent's rules are the definition's must-never lines, then its instructions
    And the context names no instruction text from the site

  Scenario: A run names what it read
    When an agent's run for the core agent "announce" is taken by the runner
    Then the agent run is completed
    And the agent run record's output names the context it read
    And the agent procedure was given the context in a file it can read

  Scenario: A run whose agent has no registered definition does not start
    When an agent's run is taken by the runner for an automation with no registered definition
    Then the agent run is failed with the reason "context_unreadable"
    And the agent procedure was not run
