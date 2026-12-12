@backend @search
Feature: Editors list and search Stories and References best first from the site's search document
  `papyrus stories search` and `references search` answer from a per-site document (the lists read table indexes: list-from-indexes.feature; the steps here ask for "the list" with a search for the word every fixture title has) in the storage bucket, kept current by a
  stream consumer. They rank by what people and the Cyclotron think of an item and by how fresh it is, never show the text, and never scan a table. Everything
  here runs against an in-memory bucket and the real consumer, reader and command line; nothing reaches a real site.

  Scenario: An editor lists recent Stories best first
    Given a site with a fresh unrated Story, a three-week-old five-star Story and a five-week-old five-star Story
    When an editor asks for the Story list
    Then the Stories come in the order "three-weeks, fresh, five-weeks"

  Scenario: Stories rated 1 or 2 stars come after unrated Stories
    Given a site with a fresh two-star Story and a year-old unrated Story
    When an editor asks for the Story list
    Then the Stories come in the order "year-old, two-stars"

  Scenario: Unrated References are ranked by the Cyclotron's prediction
    Given a site with unrated References predicted at 0.9, 0.2 and none
    When an editor asks for the Reference list
    Then the References come in the order "likely, unpredicted, unlikely"

  Scenario: Each row shows its rating, prediction, dates, stage, status, section and type
    Given a site with a rated Story and a predicted Reference
    When an editor asks for the Story list and the Reference list as JSON
    Then each Story row has its rating, stage, status, section, type and dates and no text
    And each Reference row has its rating, prediction, arrival date, status, section and type and no text

  Scenario: Spiked and retired Stories are hidden unless asked
    Given a site with a published, a spiked and a retired Story
    When an editor asks for the Story list
    Then the listing holds only the published Story
    When an editor asks for the Story list including archived ones
    Then the listing holds all three Stories

  Scenario: Translations are hidden unless a language is asked for
    Given a site with an original Story and a Spanish translation of it
    When an editor asks for the Story list
    Then the listing holds only the original
    When an editor asks for the Story list in the language "es-419"
    Then the listing holds only the translation
    When an editor asks for the Story list in the language "all"
    Then the listing holds both Stories

  Scenario: A search needs every word and says where it matched
    Given a site with a Story titled "School board votes" and a Story that mentions a school and a board only in its text
    When an editor searches the Story list for "school board"
    Then both Stories are found and the first matched in the title and the second in the text
    When an editor searches the Story list for "school budget"
    Then no Story is found

  Scenario: A page is never empty while more matches remain
    Given a site with seven published Stories
    When an editor pages through the Stories three at a time
    Then there are three pages, none empty, and every Story appears once

  Scenario: A change to a Story reaches the search within one stream batch
    Given a site with a published Story titled "Original headline"
    When the Story is saved again as a new version titled "Fresh headline"
    And the cached copy has expired
    Then the search finds "Fresh headline" and not "Original headline"

  Scenario: A deleted Story leaves the search
    Given a site with a published Story titled "Doomed story"
    When the Story is deleted
    And the cached copy has expired
    Then the search no longer finds it

  Scenario: Search on a site that was never built says how to build it
    Given a site whose search document was never built
    When an editor asks for the Story list
    Then the command fails saying an operator runs "papyrus system search-document rebuild --write"

  Scenario: Someone who is neither an editor nor an admin is refused
    Given a site with a published Story titled "Private"
    When a reader of the hosted tool lists the Stories
    Then the tool refuses, saying finding Stories is for editors and admins

  Scenario: The rebuild previews by default and writes once
    Given a site whose Stories and References exist but whose search document was never built
    When an operator previews the search rebuild
    Then no search object is written
    When an operator runs the search rebuild with --write
    Then the document holds every Story and Reference and the built marker
    When an operator runs the search rebuild with --write again
    Then only the built marker is written

  Scenario: A deploy builds the document in the background when it was never built
    Given a site whose Stories and References exist but whose search document was never built
    When the deploy checks the search document
    Then the build is started and nothing is written yet
    When the started build runs
    Then the document holds every Story and Reference and the built marker
    When the deploy checks the search document
    Then no build is started

  Scenario: A site that deploys with an empty document store builds its Stories
    Given a site whose Stories exist and whose corpus does not yet
    When the deploy checks the search document
    And the started build runs
    Then the document holds the Stories and the built marker
