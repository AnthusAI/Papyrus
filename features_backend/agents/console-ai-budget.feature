Feature: An admin sets the site's AI budget in the newsroom, with no command line
  The AI budget is what paid agent work may spend in each cycle (a day, a week from Monday or a month, in UTC). At the budget a paid wake waits for the next
  cycle. Raising it is a person's decision, and until now only `papyrus procedures set-budget --apply` made it. That command signs in on the command line's own app
  client, which is deliberately not a person-only one, so the site's agent-policy function refused it and nobody could change the budget. The newsroom's Automation
  page now shows the budget and lets an admin change it. The console sends the request to the same function, behind the same two checks as the rung board, pause and
  resume: an admin whose token the console's own app client issued. A preview names the budget before and after and the agent work that waits now, and writes
  nothing. A save gives the same outcome as the command line's `--apply`: a new version of the agent policy with who, when and why, and every waiting wake put back
  on the site's queue, oldest first, by the function's own role. Each wake checks the new budget when it arrives, so a budget still too small leaves it waiting.

  Scenario: The budget is shown with the agent work waiting for it
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    And the site has these runs waiting for the budget cycle, oldest first: "rate|story-a|1" at "2026-11-23T08:00:00Z" and "rate|story-b|2" at "2026-11-23T09:00:00Z"
    When ada, an admin signed in on the console's app client, opens the AI budget
    Then the AI budget shows 5 dollars a week at agent policy version 1
    And the AI budget lists the waiting wakes "rate|story-a|1" and "rate|story-b|2"

  Scenario: A site with no budget set shows the default every site gets
    Given a site whose agent policy has no budget set
    When ada, an admin signed in on the console's app client, opens the AI budget
    Then the AI budget says no budget is set and the default is 10 dollars a month

  Scenario: A preview shows the change and the waiting work, and writes nothing
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    And the site has these runs waiting for the budget cycle, oldest first: "rate|story-a|1" at "2026-11-23T08:00:00Z" and "rate|story-b|2" at "2026-11-23T09:00:00Z"
    When ada, an admin signed in on the console's app client, previews a budget of 20 dollars a week because "Launch week"
    Then the preview shows 5 dollars a week becoming 20 dollars a week as agent policy version 2, with the waiting wakes "rate|story-a|1" and "rate|story-b|2"
    And the agent policy holds a budget of 5 dollars a week at version 1
    And the wake queue was given no wake

  Scenario: Saving keeps who, when and why, and sends the waiting work again oldest first
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    And the site has these runs waiting for the budget cycle, oldest first: "rate|story-b|2" at "2026-11-23T09:00:00Z" and "rate|story-a|1" at "2026-11-23T08:00:00Z"
    When ada, an admin signed in on the console's app client, saves a budget of 20 dollars a week because "Launch week"
    Then the AI budget change was saved as agent policy version 2
    And the agent policy holds a budget of 20 dollars a week at version 2
    And version 2 of the agent policy records "ada@example.test", the time "2026-11-22T09:00:00Z" and the reason "Launch week"
    And the wake queue was given the released wakes "rate|story-a|1" and "rate|story-b|2" in that order
    And the policy was written only by the policy function

  Scenario: A budget of cents and a different period is saved as typed
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    When ada, an admin signed in on the console's app client, saves a budget of 12.5 dollars a month because "Smaller, steadier"
    Then the AI budget is 12.5 dollars a month at agent policy version 2

  Scenario: Saving the budget the site already has writes no new version
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    When ada, an admin signed in on the console's app client, saves a budget of 5 dollars a week because "Same again"
    Then the AI budget change saved no new version and the policy is still version 1

  Scenario: A token from another app client cannot change the budget, and nothing is sent
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    And the site has these runs waiting for the budget cycle, oldest first: "rate|story-a|1" at "2026-11-23T08:00:00Z"
    When an agent holding an admin token from another app client saves a budget of 500 dollars a week because "More room"
    Then the AI budget was refused as "human_required", saying "Only a person signed in to the console"
    And the agent policy holds a budget of 5 dollars a week at version 1
    And the wake queue was given no wake

  Scenario: A token from another app client cannot even preview the budget
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    When an agent holding an admin token from another app client opens the AI budget
    Then the AI budget was refused as "human_required", saying "Only a person signed in to the console"

  Scenario: An editor who is not an admin cannot change the budget
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    When ed, an editor signed in on the console's app client, saves a budget of 500 dollars a week because "More room"
    Then the AI budget was refused as "not_authorized", saying "Only an admin"
    And the agent policy holds a budget of 5 dollars a week at version 1

  Scenario: A caller that says it is an agent is blocked, even on the console's client
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    When an agent on the console's app client declares itself and saves a budget of 500 dollars a week because "More room"
    Then the AI budget was refused as "blocked", saying "An agent never sets the budget"
    And the agent policy holds a budget of 5 dollars a week at version 1

  Scenario: A change with no reason is refused, and nothing is saved
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    When ada, an admin signed in on the console's app client, saves a budget of 20 dollars a week with no reason
    Then the AI budget was refused as "invalid_input", saying "needs a reason"
    And the agent policy holds a budget of 5 dollars a week at version 1
    And the wake queue was given no wake

  Scenario Outline: A change that is not a plain budget is refused, and nothing is saved
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    When ada, an admin signed in on the console's app client, sends the budget amount <amount> and the period "<period>" because "Why"
    Then the AI budget was refused as "invalid_input", saying "<words>"
    And the agent policy holds a budget of 5 dollars a week at version 1
    And the wake queue was given no wake

    Examples:
      | amount | period | words                |
      | -1     | week   | number of US dollars |
      | "20"   | week   | number of US dollars |
      | 20     | year   | period is one of     |

  Scenario: Without the site's run index and wake queue the budget is not offered, and nothing is saved
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    And the policy function has no site API or wake queue
    When ada, an admin signed in on the console's app client, saves a budget of 20 dollars a week because "Launch week"
    Then the AI budget was refused as "service_unavailable", saying "Nothing was saved"
    And the agent policy holds a budget of 5 dollars a week at version 1

  Scenario: When the waiting work cannot be sent, the budget stays saved and the person is told
    Given a site whose agent policy holds "rate" at the rung "observe" and a budget of 5 dollars a week, changed only through the policy function
    And the site has these runs waiting for the budget cycle, oldest first: "rate|story-a|1" at "2026-11-23T08:00:00Z"
    And the site's wake queue cannot be reached
    When ada, an admin signed in on the console's app client, saves a budget of 20 dollars a week because "Launch week"
    Then the AI budget was refused as "release_failed", saying "The budget was saved (policy version 2)"
    And the agent policy holds a budget of 20 dollars a week at version 2

  Scenario: The command line sends a person to the console
    Then the help for "papyrus procedures set-budget" says the site's budget is set in the newsroom console
