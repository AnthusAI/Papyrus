Feature: A person or an agent reads, checks and changes the site's lists from the command line and the hosted tools
  The newsletter and subscription lists of a site (each list's cadence, send time and time zone, rule, working document and rung) are one versioned document of the site. Four
  commands of the one operation table read and change it, so a terminal, an agent's tool and the console reach the same code and the same refusals: show the lists, check one list
  without saving it, set a list (add one or replace one whole) and remove one. Showing and checking are open to an agent at every rung. Setting and removing are an editor's or an
  admin's, whoever the actor is, a person or an agent acting for one (Ryan, 2026-12-13: no step here asks whether the actor is a person, and agent permissions wait for Dogwood). On the
  signed-in lane the change is a request to the site's function, which checks the role and writes with its own role. A document that still stores the removed requireReviewedSource
  field is refused until a save rewrites it without. Every change is a new version with who, when and why. A new list starts empty: nobody is enrolled by it. Nothing here reaches AWS.

  Background:
    Given a site with no saved lists

  Scenario: A site that never saved lists shows none
    When an agent shows the lists
    Then the lists are at version 0 and there are none

  Scenario: An admin adds a daily list and the command shows it
    When the admin "ryan" sets the list "daily" to a daily summary at 07:00 New York time because "The daily summary"
    Then the lists are at version 1 and name "daily"
    And the list "daily" is a daily list sent at "07:00" in "America/New_York"
    When an agent shows the list "daily"
    Then the answer holds only the list "daily"

  Scenario: A check says what would change and saves nothing
    Given the admin "ryan" set the list "daily" to a daily summary at 07:00 New York time because "The daily summary"
    When an agent checks the list "daily" with its send time moved to "08:00"
    Then the check says the list would change and its "sendAt" would go from "07:00" to "08:00"
    And the lists are still at version 1

  Scenario: Checking a list that is already as given says nothing would change
    Given the admin "ryan" set the list "daily" to a daily summary at 07:00 New York time because "The daily summary"
    When an agent checks the list "daily" as it is
    Then the check says nothing would change

  Scenario: A list under three stars is refused by the check and by the save
    When an agent checks the list "daily" with a minimum of 2 stars
    Then the list command is refused saying "under 3"
    When the admin "ryan" sets the list "daily" with a minimum of 2 stars because "Too low"
    Then the list command is refused saying "under 3"
    And the lists are still at version 0

  Scenario: An agent sets and removes a list as an admin does
    When an agent sets the list "daily" to a daily summary at 07:00 New York time because "The agent's daily summary"
    Then the lists are at version 1 and name "daily"
    When an agent removes the list "daily" because "Not wanted"
    Then the lists are at version 2 and there are none

  Scenario: An editor changes a list
    When the editor "ellie" sets the list "daily" to a daily summary at 07:00 New York time because "The editor's daily summary"
    Then the lists are at version 1 and name "daily"

  Scenario: An admin removes a list
    Given the admin "ryan" set the list "daily" to a daily summary at 07:00 New York time because "The daily summary"
    When the admin "ryan" removes the list "daily" because "Not wanted"
    Then the lists are at version 2 and there are none

  Scenario: On the signed-in lane the change is a request to the site's function, which writes it
    When the admin "ryan" sets the list "daily" through the site's function to a daily summary at 07:00 New York time because "The daily summary"
    Then the lists are at version 1 and name "daily"

  Scenario: The site's function takes a credential that is not a person's, and refuses a caller with no role
    When the admin "ryan" sets the list "daily" through the site's function with a credential that is not a person's
    Then the lists are at version 1 and name "daily"
    When someone with no role sets the list "weekly" through the site's function
    Then the function answers the lists change with "not_authorized"
    And the lists are still at version 1

  Scenario: A stored list that still has the removed reviewed-only field is refused until a save rewrites it
    Given the stored lists still carry the removed reviewed-only field on "daily" and "weekly"
    Then the tick that reads the lists refuses in words that they still carry "requireReviewedSource on daily, weekly"
    When an agent shows the lists
    Then the answer says the lists "daily" and "weekly" still carry "requireReviewedSource" and shows them without it
    When the admin "ryan" sets the list "daily" to a daily summary at 07:00 New York time because "Drop the removed field"
    Then no stored list carries the removed reviewed-only field

  Scenario: The deploy takes the removed field out of the stored lists, once, with nobody re-saving them
    Given the stored lists still carry the removed reviewed-only field on "daily" and "weekly"
    When the site's deploy asks the function to remove the retired list fields
    Then the function says the retired list fields were "removed" on "daily" and "weekly"
    And no stored list carries the removed reviewed-only field
    When the site's deploy asks the function to remove the retired list fields again
    Then the function says the retired list fields are "none" and nothing was written

  Scenario: The command line and the hosted tools run every list settings operation
    Then the command line and the hosted tools serve every list settings operation
