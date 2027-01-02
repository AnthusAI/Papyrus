Feature: A site can send a daily list of the runs that failed, and clear its old failures in one step
  A failed run waits under Needs attention until a person acknowledges it, but nobody is told unless they open Today. A site can name people who receive, once a day,
  the runs that failed the day before and still need a person, grouped by cause the way Today groups them, so a broken agent reads as one line with a count. The list
  is switched off until a person switches it on, because it sends email, and it goes at most once for a day however often it is asked for. A site with a long tail of
  old failures clears them in one step before its first list: every failed run before a given moment, with a reason, after a dry run, and with a record of what was
  taken that anyone can read later. A run whose outcome is unknown is never cleared this way, because settling one means reading what it wrote.

  Background:
    Given a site in "America/New_York" with failed runs on 20 and 21 December, three on 1 January from two causes, and an old run whose outcome is unknown

  Scenario: A site that set nothing sends nothing
    When the daily list is asked for at "2027-01-02T13:00:00Z"
    Then no list is sent, because it is "switched off"
    And nothing was written on the site

  Scenario: The list cannot be switched on with nobody to receive it
    When a person switches the daily list on and names no recipient
    Then the change is refused, saying there is nobody to receive it

  Scenario: An agent may not switch the list on
    When an agent switches the daily list on for "editor@example.com"
    Then the change is refused, saying only a person switches it on

  Scenario: Yesterday's failures go out once, grouped by cause, after the site's hour
    Given a person switched the daily list on for "editor@example.com" at hour 8
    When the daily list is asked for at "2027-01-02T12:00:00Z"
    Then no list is sent, because it is "before the hour"
    When the daily list is asked for at "2027-01-02T13:00:00Z"
    Then one list is sent to "editor@example.com" with the subject "Shipped: 3 runs failed on Friday 1 January (2 causes)"
    And the list says how many older failed runs still wait
    When the daily list is asked for at "2027-01-02T14:00:00Z"
    Then no list is sent, because it is "already sent for that day"

  Scenario: A dry run of the bulk acknowledgement names the old failures and writes nothing
    When a person acknowledges every failed run before "2027-01-01" as a dry run, because "The key that failed them was replaced."
    Then the answer names 2 runs in 2 groups
    And nothing was written on the site

  Scenario: A bulk acknowledgement needs a reason
    When a person acknowledges every failed run before "2027-01-01" with no reason
    Then the acknowledgement is refused, asking for a reason

  Scenario: A bulk acknowledgement clears old failures only and keeps a record
    When a person acknowledges every failed run before "2027-01-01", because "The key that failed them was replaced."
    Then the 2 old failed runs need nobody any more and say who acknowledged them
    And the run whose outcome is unknown and the runs of 1 January still need a person
    And the site keeps a record with the reason, who did it and the 2 run ids
