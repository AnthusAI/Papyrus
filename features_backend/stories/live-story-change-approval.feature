Feature: An agent's change to a live Story waits for a person
  Once a Story is published, what readers see changes only when a person decides it should. An agent (one that declared
  actorKind agent, on the command line, over the hosted tools or in a procedure run) that publishes a new version of a
  published Story, or takes it down, changes nothing public: it is answered approval-required, and one review request
  in the Notification Center names the Story, the version and what would change. A person approving that request
  publishes that very version. A person's own publish goes through as before, and a Story's first publish keeps the
  site's own approval rule. This holds on every site; there is no setting for it.

  Background:
    Given a published article titled "Machines read the fine print" on a site with no publish gate setting
    And a new version of it titled "Machines skim the fine print"

  Scenario: An agent's publish of a published Story files a request and changes nothing public
    When an agent publishes the new version
    Then the publish is refused with code "approval-required"
    And the live page still reads "Machines read the fine print"
    And one open hard gate review request is about the new version
    And the request names the Story, version 1 and the title change from "Machines read the fine print" to "Machines skim the fine print"
    And the refusal names the review request and says nothing public changed

  Scenario: Trying again finds the same request
    Given an agent has tried to publish the new version
    When an agent publishes the new version
    Then the publish is refused with code "approval-required"
    And there is 1 review request

  Scenario: A person's own publish from the command line goes through
    When a person publishes the new version from the command line
    Then the live page reads "Machines skim the fine print"
    And no review request exists

  Scenario: A person's publish from the console goes through
    When a signed-in editor publishes the new version from the console
    Then the live page reads "Machines skim the fine print"
    And no review request exists

  Scenario: A person approving the request publishes that version
    Given an agent has tried to publish the new version
    When a person approves the request in the Notification Center
    Then the live page reads "Machines skim the fine print"

  Scenario: An approval never publishes words it did not cover
    Given an agent has tried to publish the new version
    And the new version is changed again to "Machines ignore the fine print"
    When a person approves the request in the Notification Center
    Then the console is refused with code "approval-stale"
    And the live page still reads "Machines read the fine print"

  Scenario: After a person approves, the agent's retry is let through
    Given an agent has tried to publish the new version
    And a person approves the review request
    When an agent publishes the new version
    Then the live page reads "Machines skim the fine print"

  Scenario: An agent's approval does not count
    Given an agent has tried to publish the new version
    When an agent approves the review request
    And an agent publishes the new version
    Then the publish is refused with code "approval-required"
    And the live page still reads "Machines read the fine print"

  Scenario: An agent taking a live Story down waits for a person, and the approval takes it down
    When an agent unpublishes the Story
    Then the publish is refused with code "approval-required"
    And the live page still reads "Machines read the fine print"
    And one open hard gate review request asks to take the Story down
    When a person approves the request in the Notification Center
    Then the Story is not live

  Scenario: An agent's first publish follows the site's own rule
    Given a saved draft article on a site with no publish gate setting
    When an agent publishes the draft
    Then the item is published
    And no review request exists

  Scenario: The agent is told plainly who decides
    When an agent publishes the new version
    Then the agent's answer is approval-required with a usage line saying a person approves it in the Notification Center
    And the answer's hint says a person approves the request and that approving it publishes version 1
