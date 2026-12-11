@backend @search
Feature: Editors list Stories and References from the table indexes, with no search document
  `papyrus stories list` and `papyrus references list` page an existing table index by its partition and sort key, newest first, with the cursor the index returns. They
  never scan a table and never read the search document, so they answer on a site that has no search document bucket. Ranked or multi-field discovery is `search`.

  Scenario: A site with no search document lists its Stories newest first
    Given a site with no search document and three current Stories and a page
    When an editor lists the Stories through the papyrus tool
    Then the listed Stories are in the order "newest, middle, oldest"
    And only the version-state index was read and the search document was never touched

  Scenario: The command line lists without the hosted group check
    Given a site with no search document and three current Stories and a page
    When a signed-in editor lists the Stories from the papyrus command line
    Then the listed Stories are in the order "newest, middle, oldest"

  Scenario: A stage reads its own index and pages with the cursor
    Given a site with no search document and five Stories in the reporting stage
    When an editor lists the Stories in the "reporting" stage two at a time through the papyrus tool
    Then the pages hold "s0, s1" then "s2, s3" then "s4"

  Scenario: Rows the list drops never shorten a page
    Given a site with no search document and Stories with pages among them
    When an editor lists the Stories three at a time through the papyrus tool
    Then the first page holds "a, b, c" and the next page holds "d"

  Scenario: A site with no search document lists its References newest first and by prediction
    Given a site with no search document and two References and a predicted pending Reference
    When an editor lists the References through the papyrus tool
    Then the listed References are in the order "arrived-last, arrived-first"
    When an editor lists the References sorted by prediction through the papyrus tool
    Then the listed References are in the order "likely"
    And only the reference indexes were read and the search document was never touched

  Scenario: The command line lists since today in the site's day, not the UTC day
    Given a site in New York at 10 PM on 10 December with a Reference from that afternoon and one from the day before
    When a signed-in editor lists the References since today from the papyrus command line with no local time zone
    Then the listed References are in the order "afternoon"

  Scenario: Every list bounds the sort key its index declares in the data schema
    # `references list --status accepted --since 3d` failed on every site with "Unknown field argument updatedAt": the status index sorts by
    # curationStatusUpdatedAt, and the list named updatedAt (PPY-6326a5).
    When the list indexes are compared with the data schema
    Then each list bounds the sort key the schema declares for its query field
    And a References list in one status since a date bounds the time its status last changed

  Scenario: A filter no index serves is refused and points to search
    Given a site with no search document and three current Stories and a page
    When an editor lists the Stories in a section through the papyrus tool
    Then the tool refuses the section filter and points to papyrus stories search
