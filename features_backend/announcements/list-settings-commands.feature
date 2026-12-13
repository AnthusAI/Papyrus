Feature: A person or an agent reads and checks the site's lists from the command line and the hosted tools, and an admin who is a person changes them
  The newsletter and subscription lists of a site (each list's cadence, send time and time zone, rule, working document and rung) are one versioned document of the site. Four
  commands of the one operation table read and change it, so a terminal, an agent's tool and the console reach the same code and the same refusals: show the lists, check one list
  without saving it, set a list (add one or replace one whole) and remove one. Showing and checking are open to an agent at every rung. Setting and removing are an admin who
  is a person: an agent is blocked, an editor is not authorized, and on the signed-in lane the change is a request to the site's function, which checks that the credential is a
  person's and writes with its own role. Every change is a new version with who, when and why. A new list starts empty: nobody is enrolled by it. Nothing here reaches AWS.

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

  Scenario: An agent shows and checks but may never set or remove
    Given the admin "ryan" set the list "daily" to a daily summary at 07:00 New York time because "The daily summary"
    When an agent sets the list "daily" to a daily summary at 07:00 New York time because "No"
    Then the list command is refused with the code "blocked"
    When an agent removes the list "daily" because "No"
    Then the list command is refused with the code "blocked"
    And the lists are still at version 1

  Scenario: An editor is not authorized to change a list
    When the editor "ellie" sets the list "daily" to a daily summary at 07:00 New York time because "No"
    Then the list command is refused with the code "not_authorized"

  Scenario: An admin removes a list
    Given the admin "ryan" set the list "daily" to a daily summary at 07:00 New York time because "The daily summary"
    When the admin "ryan" removes the list "daily" because "Not wanted"
    Then the lists are at version 2 and there are none

  Scenario: On the signed-in lane the change is a request to the site's function, which writes it
    When the admin "ryan" sets the list "daily" through the site's function to a daily summary at 07:00 New York time because "The daily summary"
    Then the lists are at version 1 and name "daily"

  Scenario: The site's function refuses a credential that is not a person's
    When the admin "ryan" sets the list "daily" through the site's function with a credential that is not a person's
    Then the function answers the lists change with "human_required"
    And the lists are still at version 0

  Scenario: The command line and the hosted tools run every list settings operation
    Then the command line and the hosted tools serve every list settings operation
