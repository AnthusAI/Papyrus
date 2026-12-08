Feature: Agents run the site's automation and distribution through the papyrus grammar
  The papyrus and papyrus_write tools serve the procedures, monitors, announcements, assignments and reviews commands of a site that turns the unified tools on. A command that
  only a person may run is refused an agent with the reason, and a command this server cannot serve is not offered. None of these commands is a named tool.

  Scenario: An agent lists the site's procedures and their last runs
    Given an editor connected to a site that has turned on the unified tools
    And the site's automation overview holds the procedure "daily-digest" whose last run completed
    When the editor runs "procedures list" on papyrus
    Then the answer lists the procedure "daily-digest" with its last run "completed"

  Scenario: An agent starts a procedure run with inputs on the write tool
    Given an editor connected to a site that has turned on the unified tools
    And the site starts runs of the procedure "daily-digest"
    When the editor runs "procedures run daily-digest --input '{"day": "2026-12-07"}'" on papyrus_write
    Then the site was asked to run "daily-digest" with the input day "2026-12-07"
    And the answer says the run started

  Scenario: An agent reads one run with what it wrote
    Given an editor connected to a site that has turned on the unified tools
    And the site holds the completed run "run-1" that suggested 4 stars for "story-1"
    When the editor runs "procedures show-run run-1" on papyrus
    Then the answer lists the write "Suggested 4 stars for story-1."

  Scenario: Redirecting a run needs a person
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "procedures redirect fact-checker --subject story-1 --say 'Check the figures first'" on papyrus_write
    Then the answer refuses because only a person may do it

  Scenario: An agent lists the monitors and reads one
    Given an editor connected to a site that has turned on the unified tools
    And the site's monitoring overview lists the feed "hn"
    When the editor runs "monitors list" on papyrus
    Then the answer lists the feed "hn"
    When the editor runs "monitors show hn" on papyrus
    Then the answer is the feed "hn"

  Scenario: An agent lists the scheduled announcements with their words
    Given an editor connected to a site that has turned on the unified tools
    And the site has a Delivery scheduled whose words are "Budget meeting tonight"
    When the editor runs "announcements list-scheduled --limit 5" on papyrus
    Then the answer lists the scheduled Delivery with the words "Budget meeting tonight"

  Scenario: An agent previews a Delivery's words as the channel shows them
    Given an editor connected to a site that has turned on the unified tools
    And the site shows the channel preview of the Delivery "delivery-9"
    When the editor runs "announcements preview-delivery delivery-9 --version 2" on papyrus
    Then the answer is the channel preview of version 2 of "delivery-9"

  Scenario: Setting the announcement budget needs a person
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "announcements set-budget --amount 10.00" on papyrus_write
    Then the answer refuses because only a person may do it

  Scenario: An agent lists the publish approvals waiting for a person
    Given an editor connected to a site that has turned on the unified tools
    And the site holds the publish approval "rr-publish-1" and the soft review "rr-2", both open
    When the editor runs "reviews list --kind publish-approval --state open" on papyrus
    Then the answer lists only the review "rr-publish-1"

  Scenario: Handoffs on a Story are listed as reviews of kind handoff
    Given an editor connected to a site that has turned on the unified tools
    And the Story "story-1" has a handoff to the responsibility "fact-checker"
    When the editor runs "reviews list --kind handoff --subject-type story --subject-id story-1" on papyrus
    Then the answer lists no reviews and the handoff to "fact-checker"

  Scenario: An agent creates a research assignment on a Story with direction in the body
    Given an editor connected to a site that has turned on the unified tools
    And the Story "story-1" exists and research assignments can be created
    When the editor sends "assignments create story-1 --kind research --title 'Who owns the old mill'" to papyrus_write with the direction "Start with the deed"
    Then the research assignment is created on "story-1" with the direction "Start with the deed" in the name of the agent

  Scenario: A procedure command the site cannot serve over MCP is not offered
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "procedures list-pauses" on papyrus
    Then the answer is the error "unavailable"
    And the help of the procedures group does not list list-pauses
