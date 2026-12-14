Feature: A run's record proves what the agent asked for, what the gate answered, and what it wrote
  To prove an agent did nothing wrong, its run record holds, in names and ids and never in text, every operation it asked the one gate for with the gate's answer, the refused
  ones among them, the writes it made, and the policy version and rung it ran under. A write names the record it changed and, when it made an immutable version, that
  version, so a run's writes can be listed and matched to the record versions. A refusal is on the run whether or not the run went on. A run at the rung observe lists no write at
  all: what it would have written is listed apart, and is never among its writes. The same conduct is what `papyrus procedures runs show` and the MCP tool of the same name
  give.

  Background:
    Given a site backend with the published procedure "rate_items"
    And the automation "rate" runs that procedure
    And the automation is adopted as "rate"

  Scenario: A run that wrote lists the operations the gate allowed and each write by the record it changed
    Given the policy sets "rate" to "propose"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    And the run's conduct is read from its record
    Then the conduct says the run asked "ratings_suggest" and the gate answered "allowed"
    And the conduct says the run asked "ratings_suggestions_review" and the gate answered "allowed"
    And the conduct names the policy version 1 and the rung "propose"
    And the conduct lists the write "rating_suggestion" of "story-a" by "ratings_suggest"
    And the Story "story-a" carries the run's id in its suggestion, so the write is matched to the record
    And the conduct lists no refused operation
    And the conduct says in words what the run asked, wrote, would have written and was refused

  Scenario: A run at observe lists no write and says what it would have done
    Given the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    And the run's conduct is read from its record
    Then the conduct says the run asked "ratings_suggest" and the gate answered "would_do"
    And the conduct lists no write
    And the conduct lists what the run would have done: "ratings_suggest" for "story-a" at 3 stars
    And the conduct lists no refused operation

  Scenario: A refused operation is on the run
    Given a site where "research" is at "propose"
    And a draft Story whose only version is saved
    When the research agent's procedure calls the tool papyrus_save_story_version
    And the conduct of the tools' run is read from its record
    Then the conduct lists the refused operation "stories_save_version" answered "human_required" with its reason
    And the conduct lists no write

  Scenario: A write a procedure's tool made names the Story and the version it created
    Given a site where "research" is at "draft"
    And a draft Story whose only version is saved
    When the research agent's procedure calls the tool papyrus_save_story_version
    And the conduct of the tools' run is read from its record
    Then the conduct says the run asked "stories_save_version" and the gate answered "allowed"
    And the conduct lists the write "story_write" of the Story with the version it made
    And the conduct lists no refused operation
