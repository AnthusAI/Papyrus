Feature: Every agent has a runbook generated from its definition, the site's policy and the operation table, and the inventory is generated too
  When something is wrong with an agent a person needs the same answers every time: what wakes it, how far it may go on this site and what that allows, what it may write and must never do, how
  to pause it, how to undo what a run did, what Outcome unknown means for it and how to settle one, and who it asks. The runbook says all of that in words and marks, readable without the code.
  It is made from the agent's definition, the site's agent policy and the operation table, and from nothing else, so it cannot disagree with them: the commands it names are the operation
  table's own, and a changed definition changes it. `papyrus procedures runbook show AGENT` prints it, on the command line and over the hosted MCP tools. The inventory of every agent, the 11
  lines each, is generated from the definitions into docs/automated-processes.md, and a guard fails when the page and the definitions differ.

  Background:
    Given the core agent definitions

  Scenario: The runbook names the rung and what it allows
    Given the site's policy puts the agent "rate" at the rung "observe"
    When the runbook of "rate" is made
    Then the runbook says "Its rung on this site is observe"
    And the runbook marks each operation the agent uses as either done at this rung or asked of a person
    And the runbook says that at observe it asks a person before it does what needs a higher rung

  Scenario: An agent the site's policy does not name is off and the runbook says nothing runs
    Given the site's policy names no agents
    When the runbook of "rate" is made
    Then the runbook starts with "– Nothing runs" and says the site's policy does not name it

  Scenario: A paused agent says why nothing runs
    Given the site's policy keeps the agent "rate" at the rung "draft" but pauses it because "Checking the ratings"
    When the runbook of "rate" is made
    Then the runbook starts with "– Nothing runs" and says "Checking the ratings"

  Scenario: The pausing instructions are the operation table's own
    Given the site's policy puts the agent "announce" at the rung "draft"
    When the runbook of "announce" is made
    Then the runbook's pause section names the command of the operation "agents_pause" with the agent "announce"
    And the runbook's pause section names the command of the operation "agents_resume" with the agent "announce"
    And the runbook's undo section names the commands of the operations "agents_run_writes" and "agents_undo"

  Scenario: What Outcome unknown means depends on whether the agent is safe to repeat
    Given the site's policy puts the agent "rate" at the rung "draft"
    When the runbook of "rate" is made
    Then the runbook's unknown section says the agent is safe to repeat
    When the definition of "rate" is changed so that it is not safe to repeat
    And the runbook of "rate" is made
    Then the runbook's unknown section says the agent is not safe to repeat and that the run is recorded as Outcome unknown

  Scenario: A changed definition changes the runbook
    Given the site's policy puts the agent "announce" at the rung "draft"
    When the runbook of "announce" is made
    And the definition of "announce" gains the must-never rule "Announce on a Sunday"
    And the runbook of "announce" is made again
    Then the second runbook names the rule "Announce on a Sunday" and the first does not

  Scenario: The runbook is words and marks, readable without the code
    Given the site's policy puts the agent "announce" at the rung "prepare"
    When the runbook of "announce" is made
    Then every section of the runbook holds words
    And the runbook names no source file or module
    And every operation line starts with a mark and its words

  Scenario: The signed-in command line shows a runbook for each registered agent
    Given a site whose registered agents are the core definitions and whose policy puts "rate" at the rung "propose"
    When an admin asks for the runbook of "rate"
    Then the answer is the runbook of "rate" at the rung "propose" and lists the site's agents
    When an admin asks for the runbook of "no-such-agent"
    Then the answer is refused with not_found and names the agents the site has

  Scenario: The hosted tools offer the runbook and the pauses, and read the policy through their own role
    Given the hosted tools function of a site whose media bucket is "site-bucket"
    When the hosted tools offer their commands
    Then they offer "procedures runbook show" and "procedures pauses list"
    When the agent policy is read for the site "alpha" from the hosted tools function
    Then the policy body is read from the bucket "site-bucket" by the function's own role
    And the object read is under "tenants/alpha/site/agents/" and no other prefix

  Scenario: The inventory page is the generated inventory of the definitions
    When the inventory is made
    Then it lists every core agent with its 11 template lines
    And the page docs/automated-processes.md holds exactly that inventory

  Scenario: The guard fails when the page is stale
    Given a copy of the page whose inventory block is edited by hand
    When the guard checks the page against the definitions
    Then the guard says the inventory differs and names the command that rewrites it

  Scenario: The guard fails when a definition changed and the page did not
    When the definition of "announce" gains the must-never rule "Announce on a Sunday"
    And the guard checks the page against the changed definitions
    Then the guard says the inventory differs and names the command that rewrites it
