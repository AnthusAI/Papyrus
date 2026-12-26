Feature: Saving new words on a blocked X Delivery runs the facts check on that version
  A Delivery blocked by a failed facts check used to stay blocked after a person saved better words, because the check ran only on the machine's own draft. Now saving words on
  an X Delivery runs the check on the saved version, and the command recheck runs it on the newest words already saved. A pass takes the Delivery back to ready under the review it
  has; a failure names the reason for this version. The result of an older version never stands for a newer one: a blocked Delivery whose words changed says which version was checked.

  Scenario: A person saves words the Story supports on a Delivery blocked by a failed check
    Given an X Delivery blocked because its facts check failed
    When a person saves new words the Story supports
    Then the facts check ran on the saved version
    And the Delivery is ready again

  Scenario: A person saves words the Story does not support
    Given an X Delivery blocked because its facts check failed
    When a person saves new words that the Story does not support
    Then the Delivery stays blocked with the reason for the saved version
