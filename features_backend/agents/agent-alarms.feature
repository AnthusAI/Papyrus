Feature: Each way an agent can stall raises one alarm that names the line of the runbook that says what to do
  Eight conditions raise an alarm, defined in the site's backend and heard by the operator listener, which emails the operator with the runbook line the alarm
  catalog holds for it: a wake waiting in the wake dead-letter queue; a run that stays unknown and unacknowledged after the queue's limits are used up, so no second
  delivery can settle it; a change feed whose iterator age is more than the longest one wake may run; the site's budget reached, once for each cycle; a paid model account out of credit, one alarm for each
  account; and a dropped schedule tick. None has an action of its own: nothing here pages anyone by itself. The runbook line (what broke, what stops, the first thing to do) is one list
  in the engine, and the catalog says what the list says.

  Scenario: A dead-lettered wake alarms
    Given the agent stack's synthesised alarms
    Then the alarm "WakeDeadLetterAlarm" watches "ApproximateNumberOfMessagesVisible" in "AWS/SQS" and fires at 1 or more
    And the operator catalog holds the runbook line of "WakeDeadLetterAlarm" for the site's own alarm name

  Scenario: A run that stays unknown alarms once the queue can no longer settle it
    Given a site whose attention index is empty
    And the attention index holds a run "run-old" that is unknown and has needed attention for 40 minutes
    When the agents' health check runs
    Then the oldest unknown run has waited 40 minutes
    And the health metric line reports 40 minutes for the site
    And that is at or above the unknown-run alarm's threshold of 32 minutes
    And the health metric line names the run "run-old" and no text
    And the index was read once, by its key
    Given the agent stack's synthesised alarms
    Then the alarm "UnknownRunAlarm" watches "UnknownRunMinutes" in "Papyrus/Agents" and fires at 32 or more
    And the operator catalog holds the runbook line of "UnknownRunAlarm" for the site's own alarm name

  Scenario: A run that has only just become unknown does not alarm, because its second delivery may still settle it
    Given a site whose attention index is empty
    And the attention index holds a run "run-new" that is unknown and has needed attention for 10 minutes
    When the agents' health check runs
    Then the oldest unknown run has waited 10 minutes
    And that is below the unknown-run alarm's threshold, so the run's second delivery may still settle it

  Scenario: A failed run is not an unknown run, and a quiet site reports zero
    Given a site whose attention index is empty
    And the attention index holds a run "run-failed" that is failed and has needed attention for 600 minutes
    When the agents' health check runs
    Then the oldest unknown run has waited 0 minutes
    And the health metric line reports 0 minutes for the site

  Scenario: A lagging feed alarms
    Given the agent stack's synthesised alarms
    Then every synthesised "FeedLagAlarm" watches the iterator age at 900 seconds or more
    And the operator catalog holds the runbook line of "FeedLagAlarm" for the site's own alarm name

  Scenario: The budget alarm raises once for each cycle, as the budget flag does
    Given the agent stack's synthesised alarms
    Then the alarm "BudgetReachedAlarm" watches "BudgetReached" in "Papyrus/Agents" and fires at 1 or more
    And the operator catalog holds the runbook line of "BudgetReachedAlarm" for the site's own alarm name
    # The metric line is printed once for the cycle by the runner, when it raises the cycle's one flag: features_backend/agents/spend-stop.feature.

  Scenario Outline: A paid model account that is out of credit alarms under its own name
    Given the agent stack's synthesised alarms
    Then the alarm "<alarm>" watches "<metric>" in "Papyrus/Agents" and fires at 1 or more
    And the operator catalog holds the runbook line of "<alarm>" for the site's own alarm name
    And a failed run whose error is "<error>" prints the metric "<metric>" for its site
    Examples:
      | alarm                 | metric                  | error                                                                                 |
      | OpenAiCreditAlarm     | OpenAiCreditRefused     | litellm.RateLimitError: OpenAIException - credit_balance_exhausted, insufficient_quota |
      | TypeSafeCreditAlarm   | TypeSafeCreditRefused   | 402 Your organization has no available TypeSafe API credits.                          |
      | OtherModelCreditAlarm | OtherModelCreditRefused | the model service answered 429: credit_balance_exhausted                              |

  Scenario: A model account that refuses the key itself alarms
    Given the agent stack's synthesised alarms
    Then the alarm "ModelKeyRefusedAlarm" watches "ModelKeyRefused" in "Papyrus/Agents" and fires at 1 or more
    And the operator catalog holds the runbook line of "ModelKeyRefusedAlarm" for the site's own alarm name
    And a failed run whose error is "litellm.AuthenticationError: OpenAIException - Your API key has been invalidated. token_invalidated 401" prints the metric "ModelKeyRefused" for its site

  Scenario: A stored model key near the end of its lifetime warns before it ends
    Given the agent stack's synthesised alarms
    Then the alarm "ModelKeyAgingAlarm" watches "ModelKeyAgeDays" in "Papyrus/Agents" and fires at 23 or more
    And the operator catalog holds the runbook line of "ModelKeyAgingAlarm" for the site's own alarm name
    And a run that reads a model key stored 30 days ago prints an age of 30 days with 0 days left

  Scenario: A run that failed for another reason prints no credit metric
    Then a failed run whose error is "Task timed out after 15.00 seconds" prints no credit metric

  Scenario: A dropped schedule tick alarms
    Given the agent stack's synthesised alarms
    Then the alarm "DroppedTickAlarm" watches "InvocationDroppedCount" in "AWS/Scheduler" and fires at 1 or more
    And the operator catalog holds the runbook line of "DroppedTickAlarm" for the site's own alarm name

  Scenario: Every alarm links to a runbook line, and nothing is silent or unlisted
    Given the agent stack's synthesised alarms
    Then every alarm in the runbook list is in the synthesised stack and every synthesised alarm is in the runbook list
    And no synthesised agent alarm has an action, so the operator listener is the only one who hears it
    And the runbook line of every agent alarm names a command or a place to look
