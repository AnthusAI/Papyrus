Feature: The site's AI budget is set on an admin's own sign-in
  procedures set-budget runs from the command line and the hosted tools on the caller's own sign-in, with no AWS call. A dry run says what would change and writes nothing;
  applying sends the change to the site's agent-policy function and puts the wakes that waited for the budget back on the queue. It is for the site's admin: an agent quotes
  the admin who instructed it.

  Scenario: A dry run writes nothing and names the waiting wakes
    Given a B01 budget site with one wake waiting for the budget
    When a B01 budget admin previews a weekly budget of 25 dollars from the hosted tools
    Then the B01 budget answer is a dry run that names the waiting wake
    And the B01 budget site has no budget and sent no wake

  Scenario: Applying goes through the policy function and releases the waiting wake
    Given a B01 budget site with one wake waiting for the budget
    When a B01 budget admin applies a weekly budget of 25 dollars from the hosted tools
    Then the B01 budget site holds a budget of 25 dollars a week set by a person through the policy function
    And the B01 budget waiting wake was sent

  Scenario: An agent of an admin quotes the instruction
    Given a B01 budget site with one wake waiting for the budget
    When a B01 budget agent of an admin applies a weekly budget without quoting anyone
    Then the B01 budget call is refused mentioning "on-instruction-of"
    And the B01 budget site has no budget and sent no wake

  Scenario: An editor is refused
    Given a B01 budget site with one wake waiting for the budget
    When a B01 budget editor applies a weekly budget of 25 dollars from the hosted tools
    Then the B01 budget call is refused mentioning "admin group"
    And the B01 budget site has no budget and sent no wake

  Scenario: A signed-in person in no group is refused
    Given a B01 budget site with one wake waiting for the budget
    When a B01 budget person in no group applies a weekly budget of 25 dollars from the command line
    Then the B01 budget call is refused mentioning "admin group"
    And the B01 budget site has no budget and sent no wake
