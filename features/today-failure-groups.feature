Feature: Today lists failing agents one line at a time, newest first, with the reason in plain words
  The Failing section of Today groups the failed runs that still need a person by agent and reason. Each group is one line with its count and its latest time, newest
  first, so a failure that has just begun is not buried under old repeated ones. A group opens to show its single runs. The reason is in plain words with its code beside it.
  A group whose newest failure is within 24 hours of the page's own time stands out by a heavy rule and the words "Last 24 hours"; older groups keep a light rule and say
  nothing extra. The groups are square, ink on paper, with full-strength text and no inverted fill. Checked by scripts/test-today-page.ts (what the page says and the order) and
  by the screenshots on the pull request (phone and desktop, light and dark).

  Scenario: Each agent and reason is one line with a count and a latest time, newest first
    Given Today has failed "Announce on X" once at 10:30 AM, "Announce" three times, last the day before, and "Translate" twice, last three days before
    When an editor opens Today
    Then Failing lists "Announce on X", then "Announce", then "Translate"
    And each line shows its run count and its latest time

  Scenario: A group opens to show its runs
    Given Today has a failing group of 3 runs
    When an editor opens the group
    Then each of the 3 runs is listed with its run id and, where Today has it, the time and the error

  Scenario: The reason is in plain words with the code beside it
    Given a group failed with "door_responsibility_mismatch"
    When an editor opens Today
    Then the group says the site's write door refused the write because the run was not the one responsible for it
    And the code "door_responsibility_mismatch" is beside the words

  Scenario: A failure from the last 24 hours stands out
    Given one failing group's newest failure is within 24 hours and another's is older
    When an editor opens Today
    Then only the newer group carries the words "Last 24 hours" and the heavy rule
