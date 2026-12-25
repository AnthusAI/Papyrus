Feature: A newsletter issue is read and steered through the operation table
  An issue is a Story on the board or, for a list that keeps its issue in the Delivery, the Delivery itself; the same operations take either, by its id.
  The issue Story's operations are rows of the one operation table, so the console, the command line and the MCP tools are the same call: show the issue (its entries and who owns each, what
  was left out and why, what a person removed, whether it is approved), remove an entry (a one-line reason is required), restore one a person removed, rewrite an entry's words (which pins it)
  and approve the issue. A person does all of them. An agent that has only the MCP tools may read, remove, restore and rewrite an entry a person has not pinned, and may never approve:
  an admin does that. Each change names the version it read, so a stale one is told who replaced it.

  Background:
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
      | slow-water  | 4     |
    And the assembler runs

  Scenario: A person reads the issue through the read door
    When an editor reads the issue through the read door
    Then the issue holds both entries, each written by the inserter
    And the issue is a draft and its inserter is running

  Scenario: A person removes an entry with a reason and sees it under Left out with a Restore
    When an editor removes "slow-water" from the issue saying "off topic this week"
    Then the issue shows the entries "tide-tables"
    And the issue lists "slow-water" as left out because "off topic this week", removed by "ellie"

  Scenario: A removal without a reason is refused and the issue is unchanged
    When an editor removes "slow-water" from the issue saying " "
    Then the door refused with "constraint_conflict" saying "A reason is needed"
    And the issue shows the entries "tide-tables" and "slow-water"

  Scenario: A person restores what a person removed
    Given an editor removes "slow-water" from the issue saying "off topic this week"
    When an editor restores "slow-water" to the issue
    Then the issue shows the entries "tide-tables" and "slow-water"
    And the entry "slow-water" is a person's and pinned

  Scenario: A person rewrites an entry and it is pinned
    When an editor rewrites "tide-tables" in the issue as "The tides, said plainly."
    Then the entry "tide-tables" is a person's and pinned
    And the entry "tide-tables" reads "The tides, said plainly."

  Scenario: A change that names an old version is refused and says who replaced it
    Given an editor rewrites "tide-tables" in the issue as "The tides, said plainly."
    When an editor removes "slow-water" naming the version the issue had before, saying "off topic"
    Then the door refused with "stale_version" saying "replaced version"

  Scenario: An agent with only the MCP tools removes and restores
    When an MCP agent removes "slow-water" from the issue saying "the same story ran last week"
    And an MCP agent restores "slow-water" to the issue
    Then the issue shows the entries "tide-tables" and "slow-water"

  Scenario: An agent may rewrite an entry the inserter wrote
    When an MCP agent rewrites "slow-water" in the issue as "Slow water, a year at one estuary."
    Then the entry "slow-water" reads "Slow water, a year at one estuary."

  Scenario: An admin approves, and an edit after approval returns the issue to draft
    When an admin approves the issue
    Then the issue is approved and its inserter is paused
    When an editor rewrites "tide-tables" in the issue as "The tides, said plainly."
    Then the issue is a draft and its inserter is running
    And the issue says it was edited after approval

  Scenario: The operations are rows of the one table for the CLI and the MCP tools
    Then the operation table has "announcements_issue_show" for agents from the observe rung
    And the operation table has "announcements_issue_remove", "announcements_issue_restore" and "announcements_issue_rewrite" for agents from the draft rung
    And the operation table has "announcements_issue_approve" for a person only

  Scenario: An issue that is a Delivery is read the same way, with what it left out and why
    Given a weekly list whose working document is the "delivery"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
      | slow-water  | 4     |
      | tides-again | 4     |
    And "tide-tables" and "tides-again" are based on the same source
    And the newsroom knows those Stories by their titles
    And the assembler runs
    When an editor removes "slow-water" from the issue saying "off topic this week"
    Then the issue shows the entries "tide-tables"
    And the issue lists "slow-water" as left out because "off topic this week", removed by "ellie"
    And the left out Story "tides-again" is titled "Tides again", of the kind "duplicate", because "a duplicate of Tide tables, which is in the issue"

  Scenario: A Story restored to an issue that is a Delivery comes back with the words it had
    Given a weekly list whose working document is the "delivery"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
      | slow-water  | 4     |
    And the assembler runs
    And an editor removes "slow-water" from the issue saying "off topic this week"
    When an editor restores "slow-water" to the issue
    Then the issue shows the entries "tide-tables" and "slow-water"
    And the entry "slow-water" is a person's and pinned
    And the entry "slow-water" reads "About slow-water."

  Scenario: The entries of an issue that is locked for its send do not change
    Given a weekly list whose working document is the "delivery"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    And the assembler runs
    And the issue is locked for its send
    When an editor removes "tide-tables" from the issue saying "off topic this week"
    Then the door refused with "constraint_conflict" saying "locked for sending"

  Scenario: An email that is not an issue has nothing to show
    Given a Delivery that never held a Story in a slot
    When an editor reads that Delivery as an issue
    Then the door refused with "not_found" saying "is not an issue of a newsletter"
