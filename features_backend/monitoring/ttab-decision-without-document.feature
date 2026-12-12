Feature: A TTAB decision with no document yet does not fail the whole check
  The Board's Reading Room sometimes lists a decision before it posts the decision's PDF: the record has no document address. There is nothing to
  collect for it yet. On 2026-12-10 and 2026-12-11 such a record made the TTAB monitor's page fail as a whole, so every other decision on that page
  was dropped and each daily check ended partial. A decision with no document is now left out, named in the monitor's log, and collected on the
  first search that lists its document. A document address that is present but malformed, or a record with no proceeding number or party, still
  fails the page: that is a changed API, not a decision waiting for its PDF.

  Background:
    Given the TTAB monitor is due and its search lists two decisions with documents and one decided proceeding with no document

  Scenario: The decisions with documents are collected and the check completes
    When the TTAB monitor collects
    Then the check is complete with 2 new decisions and no errors
    And the monitor's log names the proceeding that has no document

  Scenario: The decision is collected once its document is listed
    Given the TTAB monitor has collected
    When the Reading Room lists the document of that proceeding and the monitor collects again
    Then the check is complete with 1 new decision and no errors
