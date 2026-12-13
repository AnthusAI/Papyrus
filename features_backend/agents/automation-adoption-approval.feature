Feature: An agent asks to adopt an automation, and a person approves it in the newsroom
  Adopting an automation is a person's decision, and until now only `papyrus procedures adopt` made it, so an agent that registered a procedure could not finish
  the job and a person needed the command line. Adoption by an agent, over the command line or the hosted tools, files one review request instead of refusing, the same
  way the publish gate does: `rr-adopt-<automation>-<responsibility>`, a hard gate raised by "adoption-gate". Nothing is adopted until an admin approves it in
  the Notification Center, which adopts the automation (and sets the rung the agent asked for). Rejecting it, or answering with a note, leaves it unadopted.
  An admin at the newsroom can also adopt directly, with the responsibility and the rung in one action.

  Background:
    Given a site with the automation "shipped-release-catalog" that is not adopted

  Scenario: An agent's adoption files one review request and adopts nothing
    When an agent over the hosted tools asks for the rung "draft" to adopt "shipped-release-catalog" as "intake"
    Then the answer is "approval-required" naming the review request "rr-adopt-shipped-release-catalog-intake"
    And the automation is still not adopted
    And the review request is a hard gate raised by "adoption-gate" about the automation "shipped-release-catalog" asking for the rung "draft"

  Scenario: Asking again finds the same request
    Given an agent over the hosted tools has asked to adopt "shipped-release-catalog" as "intake"
    When an agent over the command line asks to adopt "shipped-release-catalog" as "intake"
    Then the answer is "approval-required" naming the review request "rr-adopt-shipped-release-catalog-intake"
    And there is one adoption request

  Scenario: An admin approving the request in the newsroom adopts it
    Given an agent over the hosted tools has asked for the rung "draft" to adopt "shipped-release-catalog" as "intake"
    When an admin approves the adoption request
    And the admin "ada" carries out the approval in the newsroom
    Then the automation is now adopted as "intake"
    And the newsroom was told to set the rung "draft"

  Scenario: An approval that names another responsibility adopts nothing
    Given an agent over the hosted tools has asked to adopt "shipped-release-catalog" as "intake"
    When an admin approves the adoption request
    And the admin "ada" carries out the approval of "rr-adopt-shipped-release-catalog-intake" as "accept"
    Then the newsroom refuses saying it is not about adopting "shipped-release-catalog" as "accept"
    And the automation is still not adopted

  Scenario: An unanswered request adopts nothing when the newsroom is asked to carry it out
    Given an agent over the hosted tools has asked to adopt "shipped-release-catalog" as "intake"
    When the admin "ada" carries out the approval in the newsroom
    Then the newsroom refuses saying it is not approved by a person
    And the automation is still not adopted

  Scenario: A rejected request leaves the automation unadopted and tells the agent
    Given an agent over the hosted tools has asked to adopt "shipped-release-catalog" as "intake"
    When an admin rejects the adoption request
    And an agent over the hosted tools asks to adopt "shipped-release-catalog" as "intake"
    Then the answer is "approval-rejected" naming the review request "rr-adopt-shipped-release-catalog-intake"
    And the automation is still not adopted

  Scenario: An agent cannot approve its own request
    Given an agent over the hosted tools has asked to adopt "shipped-release-catalog" as "intake"
    When the agent answers the review request with approve
    Then the answer is refused saying adopting an automation requires a person
    And the automation is still not adopted

  Scenario: A request for an automation that is already adopted as that responsibility needs no approval
    Given the automation "shipped-release-catalog" is adopted as "intake"
    When an agent over the hosted tools asks to adopt "shipped-release-catalog" as "intake"
    Then the answer says nothing needs approving
    And there is no adoption request

  Scenario: A request to adopt as another responsibility than the one it has is refused
    Given the automation "shipped-release-catalog" is adopted as "intake"
    When an agent over the hosted tools asks to adopt "shipped-release-catalog" as "accept"
    Then the request is refused saying it is already adopted as "intake"

  Scenario: A move to another responsibility is asked for by naming the one it has now, and a person approves it
    Given the automation "shipped-release-catalog" is adopted as "intake"
    When an agent over the hosted tools asks to move "shipped-release-catalog" from "intake" to "accept"
    Then the answer is "approval-required" naming the review request "rr-adopt-shipped-release-catalog-accept"
    And the automation is still adopted as "intake"
    When an admin approves the adoption request
    And the admin "ada" carries out the approval of "rr-adopt-shipped-release-catalog-accept" as "accept"
    Then the automation is now adopted as "accept"

  Scenario: A move that names the wrong current responsibility is refused
    Given the automation "shipped-release-catalog" is adopted as "intake"
    When an agent over the hosted tools asks to move "shipped-release-catalog" from "improve" to "accept"
    Then the request is refused saying it is adopted as "intake", not "improve"

  Scenario: An admin at the newsroom adopts it directly
    When the admin "ada" adopts "shipped-release-catalog" as "intake" in the newsroom
    Then the automation is now adopted as "intake"
    And there is no adoption request

  Scenario: An editor at the newsroom cannot adopt
    When the editor "ed" adopts "shipped-release-catalog" as "intake" in the newsroom
    Then the newsroom refuses saying only an admin adopts
    And the automation is still not adopted

  Scenario: A command line session never adopts directly, even for a person
    When a signed-in command line session asks to adopt "shipped-release-catalog" as "intake"
    Then the answer is "approval-required" naming the review request "rr-adopt-shipped-release-catalog-intake"
    And the automation is still not adopted
