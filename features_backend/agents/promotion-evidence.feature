Feature: A person sees the evidence before raising an agent's rung
  A site starts quiet and is promoted by a person, on evidence. For an agent, `papyrus procedures evidence show ID` (the operation `agents_evidence`, offered on the hosted MCP tools too, so an agent that has only the tools reads it) counts the decisions people recorded on
  what it proposed since its current rung began: a review it raised that a person approved or acknowledged was accepted, one answered with
  feedback was changed, and one rejected was rejected (a review that timed out was decided by nobody and is not counted). Agreement is the share
  accepted with its 95% interval. The agent is ready to promote when the lower bound meets the target, the way automatic acceptance learns its
  threshold, so there is no fixed count: a handful of decisions leaves the interval too wide and the answer says so. The operation only reads. It
  never changes a rung; a person does that with `papyrus procedures set-rung`, and a demotion is the same one operation, read at the agent's next wake.

  Background:
    Given a site where "announce" was set to "draft" with the command

  Scenario: Proposals people accepted raise agreement until the agent is ready to promote
    Given the agent "announce" raised 40 reviews that people approved
    When an admin asks for the evidence on "announce"
    Then the evidence counts 40 accepted, 0 changed and 0 rejected
    And the agreement is 40 of 40 with a lower bound at or above the target of 90%
    And the evidence says the agent is ready to promote

  Scenario: Rejected proposals lower agreement
    Given the agent "announce" raised 20 reviews that people approved
    And the agent "announce" raised 20 reviews that people rejected
    When an admin asks for the evidence on "announce"
    Then the evidence counts 20 accepted, 0 changed and 20 rejected
    And the agreement is 20 of 40 with an upper bound under the target of 90%
    And the evidence says the agent is below target

  Scenario: Feedback counts as a change, not as agreement
    Given the agent "announce" raised 3 reviews that people approved
    And the agent "announce" raised 2 reviews that people answered with feedback
    When an admin asks for the evidence on "announce"
    Then the evidence counts 3 accepted, 2 changed and 0 rejected
    And the agreement is 3 of 5

  Scenario: Too little evidence says so rather than guessing
    Given the agent "announce" raised 5 reviews that people approved
    When an admin asks for the evidence on "announce"
    Then the agreement is 5 of 5 with a lower bound under the target of 90%
    And the evidence says there is too little evidence
    And the evidence does not say the agent is ready to promote

  Scenario: No decisions yet
    When an admin asks for the evidence on "announce"
    Then the evidence says there are no decisions yet

  Scenario: A review nobody answered is not a decision
    Given the agent "announce" raised 4 reviews that timed out
    And the agent "announce" raised 1 review that people approved
    When an admin asks for the evidence on "announce"
    Then the evidence counts 1 accepted, 0 changed and 0 rejected

  Scenario: Another agent's reviews are not counted
    Given the agent "rate" raised 6 reviews that people rejected
    When an admin asks for the evidence on "announce"
    Then the evidence says there are no decisions yet

  Scenario: Only the decisions made since the current rung began count
    Given the agent "announce" raised 10 reviews that people rejected, answered before the rung began
    And the agent "announce" raised 3 reviews that people approved
    When an admin asks for the evidence on "announce"
    Then the evidence counts 3 accepted, 0 changed and 0 rejected
    When an admin asks for the evidence on "announce" over every rung
    Then the evidence counts 3 accepted, 0 changed and 10 rejected

  Scenario: The evidence is read by index and changes nothing
    Given the agent "announce" raised 40 reviews that people approved
    When an admin asks for the evidence on "announce"
    Then every read was a read of an index
    And the site's policy is still version 1 and "announce" is still at "draft"

  Scenario: A demotion takes effect at the agent's next wake
    Given the agent "announce" raised 20 reviews that people rejected
    When an admin runs set-rung for "announce" to "observe" because "Its drafts were rejected" and applies it
    Then a wake for "announce" starts under policy version 2 at the rung "observe"

  Scenario: An agent that is not defined is refused
    When an admin asks for the evidence on "poet"
    Then the evidence is refused naming the agents there are

  Scenario: The evidence is one operation of the table, offered to every way in
    Then "agents_evidence" is an operation of the table that only reads
    And "papyrus procedures evidence show" is among the commands the hosted tools offer
    And "papyrus procedures show-evidence" is not a command of the site
