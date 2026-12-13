Feature: Tactus tools a site's cataloging procedure uses
  A site's own procedure turns an accepted Reference into a Story of one of the site's types, or into evidence on the Story it is already about. It reads the
  Reference, finds an existing Story by the slug it would have, looks in the knowledge base for the Stories that share the Reference's concepts, creates a Story
  of the site's type, and suggests stars for a person to confirm. Story types are the site's data, so the tool takes whatever type the site names and checks it
  against the site's own list when that list can be read. Reading never asks the gate. Creating asks for stories_create and suggesting stars asks for
  ratings_suggest, so an agent's rung limits both.

  Scenario: A procedure creates a Story of a type the site names
    Given a site that offers the Story types "release, article, post"
    When a procedure creates a Story in "open-weights" with the type "release"
    Then the new Story's type is "release"

  Scenario: A type the site does not offer is refused before anything is written
    Given a site that offers the Story types "release, article, post"
    When a procedure creates a Story in "open-weights" with the type "rumour"
    Then the tool refuses because "rumour" is not one of the site's Story types
    And no Story was created

  Scenario: A procedure that names no type gets the site's default
    Given a site whose default Story type is "release" among "release, article, post"
    When a procedure creates a Story in "open-weights" with no type
    Then the new Story's type is "release"

  Scenario: A procedure reads a Reference with its summary and the start of its text
    Given an accepted Reference "Acme releases Voice 2.0" whose captured text is 9000 characters long
    When a procedure reads the Reference with at most 6000 characters of text
    Then it gets the Reference's title, address and curation status "accepted"
    And it gets the curation summary and the first 6000 characters of the text, marked as cut short

  Scenario: A procedure finds a Story by its slug in any stage
    Given a draft Story at reporting with the slug "acme-voice-2-0"
    When a procedure looks for the Story "acme-voice-2-0"
    Then it finds the Story with its type, stage, body and front matter, also as a JSON object
    When a procedure looks for the Story "acme-voice-3-0"
    Then it is told no Story was found

  Scenario: An agent at draft suggests stars beside the rating
    Given a site where "research" is at "draft"
    And a draft Story whose only version is saved
    When the research agent's procedure suggests 4 stars for the Story
    Then the Story has a suggestion of 4 stars by the agent and no rating
    And the run's gate refusals name nothing

  Scenario: An agent at observe suggests nothing and the run lists the suggestion it would have made
    Given a site where "research" is at "observe"
    And a draft Story whose only version is saved
    When the research agent's procedure suggests 4 stars for the Story
    Then the tool answers the procedure that the call was recorded as what the run would do and nothing was written
    And the Story has no suggestion
    And the run's gate refusals name nothing
    And the run's conduct lists "ratings_suggest" as what it would have done to the Story with 4 stars

  Scenario: A Story a person rated keeps the person's rating
    Given a site where "research" is at "draft"
    And a draft Story whose only version is saved and that a person rated 5 stars
    When the research agent's procedure suggests 3 stars for the Story
    Then the tool refuses because a person's rating always wins
    And the Story has no suggestion
