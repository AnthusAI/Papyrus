@backend @topic-scope-dry-run
Feature: Choose the scope: Section or publication, period, sample
  A person or agent names a scope (one Section or the whole publication), a period on the topic date (the source publication date, else the date the Reference arrived) and a sample size, and `topics model --dry-run` says exactly
  which ready References an analysis would read: no fit, no model, no Reference text and no table listing. It reads the topic scope index and the metadata of each Reference's
  summary vector. A Reference is ready here when it is in the scope and has a summary vector; a stale vector or missing text is found when the fit reads the sampled summaries, which
  drops those and records the counts and reasons on the run. Nothing here touches production: the backend is in memory and counts every read.

  Scenario: A Section scope holds only that Section's References
    Given ready References in Security and in Policy dated this quarter
    When an editor asks "topics model --section security --period quarter --dry-run"
    Then the counts cover Security's References only
    And no fit starts and no model is called

  Scenario: The whole publication is every Section
    Given ready References in Security and in Policy dated this quarter
    When the same is asked with no Section
    Then the counts cover both Sections

  Scenario: A custom range
    Given ready References in Security dated across two years
    When an editor asks with "--from 2026-03-01 --to 2026-05-31"
    Then only References placed in that range are counted

  Scenario: A Reference with no source publication date is placed by its arrival and the answer says so
    Given ready References in Security and in Policy dated this quarter
    And two ready References in Security with no source publication date that arrived this quarter
    When the same is asked with no Section
    Then both are in scope and the answer says they were placed by their arrival date

  Scenario: Only References with a summary vector are ready, and the answer says what is checked later
    Given ready References in Security and in Policy dated this quarter
    And an accepted Reference in Security with no vector
    When the same is asked with no Section
    Then the answer counts it under "no vector" and does not sample it
    And the answer says stale vectors and missing text are checked when the fit reads the sampled summaries

  Scenario: A summary vector without a summary Message id is ready, one without text is not
    Given ready References in Security and in Policy dated this quarter
    When the same is asked with no Section
    Then the Reference whose summary came from curation, with no summary Message id, is counted ready

  Scenario: A summary vector that carries no text is left out as no text
    Given ready References in Security and in Policy dated this quarter
    And an accepted Reference in Security whose summary vector carries no summary text
    When the same is asked with no Section
    Then the answer counts it under "no text" and does not sample it

  Scenario: A scope smaller than the sample is used whole
    Given 800 ready References in scope
    When a sample of 2,000 is asked for
    Then all 800 are taken and the fraction is 1

  Scenario: A larger scope is sampled evenly over time
    Given 6,000 ready References in scope, 60 on a quiet day and 600 on a busy day
    When a sample of 2,000 is asked for
    Then the quiet day gives 20 and the busy day gives 200
    And the sample is exactly 2,000

  Scenario: The same request draws the same sample
    Given 6,000 ready References in scope, 60 on a quiet day and 600 on a busy day
    When a sample of 2,000 is asked for twice with an unchanged scope
    Then the same Reference versions are taken

  Scenario: A saved sample replays after later changes
    Given 6,000 ready References in scope, 60 on a quiet day and 600 on a busy day
    When a sample of 2,000 is asked for and saved
    And a sampled Reference is revised and an older article is imported
    Then replaying the saved sample returns the original versions
    And the later import is not in it

  Scenario: A thin scope says so
    Given a Section with twelve ready References this week
    When a week of that Section is asked for
    Then the answer gives the count of twelve
    And no Reference from another Section or period is added

  Scenario: The dry run reads the index and vector metadata only
    Given ready References in Security and in Policy dated this quarter
    When an editor asks "topics model --section security --period quarter --dry-run"
    Then the reads are scope index queries and vector metadata reads, no table listing and no Reference text
