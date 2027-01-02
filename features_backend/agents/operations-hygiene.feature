Feature: One daily hygiene sweep makes a silent failure loud, and Today says in one line whether it found anything
  A lost timer, a wake the queue gave up on, a deploy that failed and a run whose outcome never came are failures nobody is looking at. The operations hygiene sweep reads them once a
  day: it sends again the wake of an overdue record with the key its own timer used, raises one flag for each dead-letter queue that holds a message each day and one for a failed
  deploy, and counts the runs whose outcome is unknown. It reads, writes flags and re-sends wakes, and nothing else: it never retries a deploy. Each morning's Today has a hygiene line:
  clean, or what needs a person, or that the sweep did not run.

  Background:
    Given a site in New York whose day is Monday 16 November 2026, and it is noon there

  Scenario: A clean day ends clean and writes no flag
    Given the hygiene sweep finds no overdue record, no dead letter and a deploy that succeeded
    When the hygiene sweep runs
    Then the sweep says "clean" and raised no flag

  Scenario: A dead-lettered wake and a failed deploy each raise one flag, once however often the sweep runs
    Given the site's dead-letter queue holds 2 wakes and its newest deploy failed at its build step
    When the hygiene sweep runs
    And the hygiene sweep runs again
    Then the sweep says "needs a person: 1 dead-letter queue with messages; 1 failed deploy" and exactly 2 flags exist
    And the sweep did not retry the deploy

  Scenario: A reader that cannot be reached is said, never skipped quietly
    Given the site names no queue and no deploy to read
    When the hygiene sweep runs
    Then the sweep says it could not check "dead-letter queues" and "the newest deploy"

  Scenario: Today says in one line that the sweep ran and found nothing
    Given a "hygiene" run that found nothing and ended with "clean"
    When Today is read
    Then Today's hygiene line reads "Hygiene: clean."

  Scenario: Today says when the sweep is switched off instead of calling the day clean
    Given a "hygiene" run that found nothing and ended with "rung_off"
    When Today is read
    Then Today's hygiene line reads "Hygiene: the sweep is switched off, so it checked nothing."

  Scenario: Today says when the sweep did not run
    When Today is read
    Then Today's hygiene line reads "Hygiene: the sweep has not run in this day."

  Scenario: Today says when the sweep itself failed
    Given a "hygiene" run that failed with "procedure_error"
    When Today is read
    Then Today's hygiene line is the state "failed"
