Feature: The automation and distribution commands moved to the papyrus grammar
  Procedures, the agents and automations that were commands of their own, research and reporting, handoffs and the announcements commands now have one name each. A person who answers a review on the command line is recorded as that person.

  Scenario: A person answering a review on the command line is recorded as a person
    Given an open review request "review-1" and an editor named "Ada Editor" signed in
    When the editor types "papyrus reviews answer review-1 --revision 2026-12-07T10:00:00Z --decision approve"
    Then the review is answered by "Ada Editor" and not by an agent

  Scenario: A definitions command runs under its new name
    Given a folder with no site definitions
    When someone runs "papyrus procedures validate-definitions" on that folder
    Then the command succeeds and lists the core definitions
