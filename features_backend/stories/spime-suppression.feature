Feature: An editor suppresses earlier comparisons after publishing a correction
  The correction remains available while readers lose access to withheld versions. Editors can retry an interrupted purge.

  When an earlier version contains confidential reporting, editors can suppress it throughout
  the public comparisons and retain the dated correction. They can safely repeat a suppression
  request and see whether the public cache has finished updating.

  Scenario: The cache purge fails and the editor repeats the request
    Given an authenticated editor and a story with two earlier public versions and a dated correction
    When the editor suppresses history for that correction and a story refresh fails
    Then a single private decision withholds both versions and records the reused picture digest
    And the editor sees that the decision was saved and the refresh needs a retry
    When the editor repeats the request while a successful purge is still running
    Then the editor sees the purge is in progress
    When the editor checks again after invalidation completes
    Then there is one suppression decision, one successful refresh and a completed purge
