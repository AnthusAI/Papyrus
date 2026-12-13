Feature: A site writes what a good Story is, for each Story type, and the star suggestion starts from it
  Different publications, and different kinds of Story on one publication, are good in different ways. A person writes the site's quality rubric: one text for
  each Story type the site has and one site-wide text for every type that has none of its own. It is saved as the next version of the site's quality-rubric
  guidelines, read and changed through the same commands on the command line and the hosted tools, and it is the editorial guidance the star suggestion's
  Cyclotron decision puts in front of what it learns, so the optimizer never rewrites it.

  Scenario: A site that has written no rubric reads none and the version to quote for its first
    Given a site that has written no quality rubric
    When the quality rubric for the type "release" is read
    Then there is no rubric for it
    And the version to quote is "none"

  Scenario: A person writes the rubric of one Story type
    Given a site that has written no quality rubric
    When an admin writes the quality rubric "A release note names what changed and what it breaks." for the type "release"
    And the quality rubric for the type "release" is read
    Then the rubric is "A release note names what changed and what it breaks." and it is the rubric of that type
    And the rubric is saved as version 1 of the quality-rubric guidelines

  Scenario: A type with no rubric of its own is judged by the site-wide rubric
    Given a site whose quality rubric for the type "release" is "Names what changed." and whose site-wide rubric is "Reports something checkable."
    When the quality rubric for the type "article" is read
    Then the rubric is "Reports something checkable." and it is the site-wide rubric
    When the quality rubric for the type "release" is read
    Then the rubric is "Names what changed." and it is the rubric of that type

  Scenario: Writing one type's rubric keeps the others
    Given a site whose quality rubric for the type "release" is "Names what changed." and whose site-wide rubric is "Reports something checkable."
    When an admin writes the quality rubric "Leads with the finding." for the type "article"
    And the quality rubric for the type "release" is read
    Then the rubric is "Names what changed." and it is the rubric of that type
    And the site-wide rubric is still "Reports something checkable."

  Scenario: A rubric is removed with clear and the type falls back to the site-wide one
    Given a site whose quality rubric for the type "release" is "Names what changed." and whose site-wide rubric is "Reports something checkable."
    When an admin clears the quality rubric of the type "release"
    And the quality rubric for the type "release" is read
    Then the rubric is "Reports something checkable." and it is the site-wide rubric

  Scenario: A stale version is refused and nothing is saved
    Given a site whose quality rubric for the type "release" is "Names what changed." and whose site-wide rubric is "Reports something checkable."
    When an admin quoting the version "none" writes the quality rubric "Other." for the type "release"
    Then the write is refused as a stale revision
    And the quality rubric for the type "release" is still "Names what changed."

  Scenario: Only an admin writes a rubric
    Given a site that has written no quality rubric
    When an editor who is not an admin writes the quality rubric "Anything." for the type "release"
    Then the write is refused because only an admin saves
    And the site has still written no quality rubric

  Scenario: A name that is not a Story type is refused
    Given a site that has written no quality rubric
    When an admin writes the quality rubric "Anything." for the type "Not A Type"
    Then the write is refused naming the type
