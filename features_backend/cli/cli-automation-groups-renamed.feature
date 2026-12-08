Feature: The automation and distribution commands moved to the papyrus grammar
  Procedures, the agents and automations that were commands of their own, research and reporting, handoffs and the announcements commands now have one name each. An old name is
  never run: the answer says its new name and the exact usage line. A person who answers a review on the command line is recorded as that person.

  Scenario: A former agents command points to its procedures name
    When someone runs "papyrus agents wake fact-checker"
    Then the command is refused with "'agents wake' is now 'procedures wake'" and the usage of procedures wake
    And no site call was made

  Scenario: A former automations command points to its procedures name
    When someone runs "papyrus automations runs --id daily-digest"
    Then the command is refused with "'automations runs' is now 'procedures list-runs'" and the usage of procedures list-runs
    And no site call was made

  Scenario: Former research and reporting commands point to assignments
    When someone runs "papyrus research create --title Mill"
    Then the command is refused with "'research create' is now 'assignments create'" and the usage of assignments create
    When someone runs "papyrus reporting run --assignment assignment-7"
    Then the command is refused with "'reporting run' is now 'assignments run'" and the usage of assignments run

  Scenario: A former announcements command points to its new name
    When someone runs "papyrus announcements recent --limit 5"
    Then the command is refused with "'announcements recent' is now 'announcements history'" and the usage of announcements history
    When someone runs "papyrus announcements settings set --mode on"
    Then the command is refused with "'announcements update-settings' or 'announcements set-budget'" and the usage of announcements update-settings

  Scenario: A person answering a review on the command line is recorded as a person
    Given an open review request "review-1" and an editor named "Ada Editor" signed in
    When the editor types "papyrus reviews answer review-1 --revision 2026-12-07T10:00:00Z --decision approve"
    Then the review is answered by "Ada Editor" and not by an agent

  Scenario: A definitions command runs under its new name
    Given a folder with no site definitions
    When someone runs "papyrus procedures validate-definitions" on that folder
    Then the command succeeds and lists the core definitions
