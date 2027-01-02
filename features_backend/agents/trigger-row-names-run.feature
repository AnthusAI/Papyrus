Feature: A monitor trigger row names its run as soon as the run record exists
  A monitor's trigger row used to learn its run's id only after the policy gate, so a first attempt that died before that point left a row that said
  started and named no run. The Automation page then listed the run as started outside the automation, and the only link from the row to the record was
  the wake key. The run record's id comes from the wake key, so it is known the moment the record exists. The runner now writes the run's id on the
  trigger row at that moment and changes nothing else on the row; the row moves to running only after the policy gate lets the run begin.

  Background:
    Given the TTAB monitor has a trigger row that says started and names no run

  Scenario: A run that dies before the policy gate leaves a row that names it
    When the runner takes the wake for that row and dies at the policy gate
    Then the trigger row names the run record
    And the trigger row still says started

  Scenario: A run the policy gate lets begin moves the row to running
    When the runner takes the wake for that row and the policy gate lets the run begin
    Then the trigger row names the run record
    And the trigger row says running

  Scenario: A row that cannot be updated does not stop the run
    When the runner takes the wake for that row but the row cannot be updated
    Then the run finishes and is recorded
