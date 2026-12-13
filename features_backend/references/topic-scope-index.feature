@backend @topic-scope-index
Feature: References are read by Section and source date
  A topic analysis reads the ready References of one Section, or of the whole publication, inside a period on the source publication date. The Reference table has no
  index on the Section or the source date, so a scope used to be a whole-table read. One sparse index on the Reference (partition "<corpusId>#<sectionId>", sort
  sourcePublishedAt) answers a Section and a period as one range query. Only a current, accepted, not archived Reference with a source date that begins with an ISO day is
  in it. Nothing here touches production: the backend is in memory and counts every read.

  Scenario: A Section and period is one range query
    Given accepted References in Security dated across two years
    When Security is read for one quarter
    Then only that quarter's References are returned
    And the Reference table is not listed

  Scenario: The publication is every Section
    Given accepted References in Security dated across two years
    And accepted References in Policy and in no Section dated in the same quarter
    When the publication is read for the same quarter
    Then References from every Section and from no Section are returned
    And the Reference table is not listed

  Scenario: Only current accepted References are indexed
    Given a pending Reference, a rejected one and an archived one
    Then none of them has the key

  Scenario: A change of Section moves the Reference
    Given accepted References in Security dated across two years
    When an accepted Reference moves from Security to Policy
    Then it is read under Policy and no longer under Security

  Scenario: A Reference with no source date has the key but is not in a source-date period
    Given an accepted Reference with no source date
    Then it has the key and the source-date index does not return it

  Scenario: A Reference that leaves the accepted state leaves the index
    Given accepted References in Security dated across two years
    When an accepted Reference is archived
    Then it is no longer read under Security

  Scenario: The backfill sets the key once
    Given accepted References written before the index existed
    When the backfill runs twice
    Then the first run sets their keys and the second writes nothing

  Scenario: A scope read costs requests in proportion to the scope
    Given accepted References in Security dated across two years
    When Security is read for one quarter
    Then the reads are index queries only, one for each partition asked for
