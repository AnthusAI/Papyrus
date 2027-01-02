Feature: An agent's change to a live Story follows the site's approval setting
  An agent changes a published Story under the same rule as a person: the site's own publish approval setting. There is no separate
  rule for a Story that is already published (the earlier rule that held every agent change for a person was removed on 2026-12-13;
  the permission design comes later). A site that does not require approval lets the agent's new version or takedown through. A site
  that requires approval holds the agent's publish and files one review request, which a person approves in the Notification Center.

  Background:
    Given a published article titled "Machines read the fine print" on a site with no publish gate setting
    And a new version of it titled "Machines skim the fine print"

  Scenario: On a site that does not require approval an agent's publish goes through
    When an agent publishes the new version
    Then the live page reads "Machines skim the fine print"
    And no review request exists

  Scenario: On a site that does not require approval an agent can take a live Story down
    When an agent unpublishes the Story
    Then the Story is not live
    And no review request exists

  Scenario: On a site that requires approval an agent's publish files a request and changes nothing public
    Given the site's publish approval is required
    When an agent publishes the new version
    Then the publish is refused with code "approval-required"
    And the live page still reads "Machines read the fine print"
    And one open hard gate review request is about the new version
    And the refusal names the review request and says nothing public changed

  Scenario: A person approving the request publishes that version
    Given the site's publish approval is required
    And an agent has tried to publish the new version
    When a person approves the request in the Notification Center
    Then the live page reads "Machines skim the fine print"

  Scenario: The agent is told plainly who decides
    Given the site's publish approval is required
    When an agent publishes the new version
    Then the agent's answer is approval-required with a usage line saying a person approves it in the Notification Center
    And the answer's hint says a person approves the request and that approving it publishes version 1
