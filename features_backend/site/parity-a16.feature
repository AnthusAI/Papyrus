Feature: The site settings an admin changes run on the caller's own sign-in from the command line and the hosted tools
  The three verbs of work item A16 that move (publish approval and the two story-history settings) run through the one registered command, on the caller's own client,
  with no AWS call. A caller below the admin group is refused with one plain message, an agent may not turn publish approval off, and the record of who acted names
  the person with the value before and after.

  Scenario: Publish approval answers the same on the command line and the hosted tools
    Given an A16 site that enforces the group rules
    When an A16 admin sets publish approval to "required" from the command line and from the hosted tools
    Then both A16 answers are the same and end with "approval not_required -> required	written"
    And the A16 site stores the approval "required" set by "ada@example.test"

  Scenario: An editor is refused the publish approval setting
    Given an A16 site that enforces the group rules
    When an A16 editor sets publish approval to "required" from the hosted tools
    Then the A16 call is refused as a verb for the admin group
    And the A16 site has no write

  Scenario: An agent may not turn publish approval off
    Given an A16 site that enforces the group rules
    When an A16 admin agent sets publish approval to "not_required" quoting an instruction
    Then the A16 call is refused as a decision only a person makes

  Scenario: The audit record names the person with the value before and after
    Given an A16 site that enforces the group rules
    When an A16 admin sets publish approval to "required" from the hosted tools
    Then the A16 audit record names "ada@example.test" with the approval going from "not_required" to "required"

  Scenario: The story history mode is set on the hosted tools
    Given an A16 site that enforces the group rules
    When an A16 admin sets the story history mode to "full" from the hosted tools
    Then the A16 answer starts with "Story history mode: full."
