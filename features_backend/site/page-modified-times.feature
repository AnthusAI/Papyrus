@backend @page-dates
Feature: A page tells machines when its Story was last changed
  The structured data and the article meta tags of a Story page carry full timestamps with a zone: the time it was published and the time its newest public
  version went live. Before this, a Story corrected on December 15 still said it was last modified on the day it was published. An editor's own `updated`
  still wins, a date is never earlier than publication, and a Story that only ever had a date keeps the date.

  Scenario: A Story corrected on a later day carries the later time
    Given a Story published on "2026-11-10T14:03:22Z" whose newest public version went live on "2026-12-15T12:04:13Z"
    Then the page says it was published at "2026-11-10T14:03:22Z" and modified at "2026-12-15T12:04:13Z"

  Scenario: A Story never changed has equal times
    Given a Story published on "2026-11-10T14:03:22Z" that has only one version
    Then the page says it was published at "2026-11-10T14:03:22Z" and modified at "2026-11-10T14:03:22Z"

  Scenario: An editor's own updated day is not earlier than publication
    Given a Story published on "2026-11-10T14:03:22Z" whose front matter says it was updated on "2026-10-01"
    Then the page says it was published at "2026-11-10T14:03:22Z" and modified at "2026-11-10T14:03:22Z"
