Feature: An approved issue is handed to the site once, and closed from what Caducus says happened
  The run that sends an issue is not the site: the shared runner holds none of the site's queues. It asks the site's own broadcast function, the one an X post goes through, to hand the
  attempt over. The site reads its own record of the Delivery first and refuses anything no person let go. Caducus then makes one message for each reader. Each minute the site's flush
  function reads what Caducus recorded and closes the Delivery: Sent only when readers were mailed, Failed when none was, and Outcome unknown for as long as nobody can say. Settling
  only reads, so it can never send. Nothing here reaches a real reader: the mail provider is a stand-in that records what it is given.

  Background:
    Given the newsroom "machines" at "2026-11-15T15:00:00Z", whose lists work at the rung "prepare"
      | list   | name       | cadence | sent         | working document |
      | weekly | The weekly | weekly  | monday 04:00 | delivery         |
    And the readers "ann, bo" confirmed the list "weekly"
    And the Story "agents-that-lie" goes live with 4 stars at "2026-11-17T15:00:00Z"

  Scenario: The issue is handed over once, mailed once to each reader, and recorded as sent
    When "ryan" approves the issue "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T09:05:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And the issue "roundup:weekly:2026-W48" is "sent" after 1 attempt, counting "2 sent"
    And the issue "roundup:weekly:2026-W48" is recorded as having sent "agents-that-lie"
    And its Announcement "roundup:weekly:2026-W48" is released

  Scenario: The site refuses an issue no person approved, whoever asks
    When an attempt is forced open on the unapproved issue "roundup:weekly:2026-W48" and handed to the site at "2026-11-23T09:05:00Z"
    Then the site refuses it because "the version that would go is not approved"
    And nobody was mailed

  Scenario: The site refuses an issue that names a list the person did not approve it for
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When the runner's event for "roundup:weekly:2026-W48" names the list "everyone" at "2026-11-23T09:00:00Z"
    Then the site refuses it because "the event does not go to the Delivery's own lists"
    And nobody was mailed
    And the issue "roundup:weekly:2026-W48" is "blocked" after 1 attempt, counting "no readers yet"

  Scenario: A machine's change after a person let the issue go is not what goes
    Given "ryan" lets the issue "roundup:weekly:2026-W48" go with the release command
    When the assembler changes the words of "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T09:05:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And the last email does not say "A line the machine added"

  Scenario: The same attempt handed over again mails nobody twice
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T09:05:00Z"
    When the runner hands over the attempt of "roundup:weekly:2026-W48" again
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else

  Scenario: Two runners send at the same moment and one attempt is made
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When a second runner sweeps while the first is handing "roundup:weekly:2026-W48" over at "2026-11-23T09:00:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And the issue "roundup:weekly:2026-W48" is "sent" after 1 attempt, counting "2 sent"

  Scenario: The queue delivers the same messages twice and each reader gets one email
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When the site's email queue delivers every message twice, and the clock moves on to "2026-11-23T09:05:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And the issue "roundup:weekly:2026-W48" is "sent" after 1 attempt, counting "2 sent"

  Scenario: The site took the issue but its answer was lost
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When the site's answer to the hand-over of "roundup:weekly:2026-W48" is lost at "2026-11-23T09:00:00Z"
    Then the issue "roundup:weekly:2026-W48" is shown as "Outcome unknown"
    When the site's email and flush functions run
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And the issue "roundup:weekly:2026-W48" is "sent" after 1 attempt, counting "2 sent"
    And its Announcement "roundup:weekly:2026-W48" is released

  Scenario: The hand-over never reached the site, so it stays unknown and nothing sends it blindly
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When the hand-over of "roundup:weekly:2026-W48" never reaches the site at "2026-11-23T09:00:00Z"
    And every wake so far is delivered again
    And the clock moves on to "2026-11-23T12:00:00Z"
    Then nobody was mailed
    And the issue "roundup:weekly:2026-W48" is shown as "Outcome unknown"
    And the issue "roundup:weekly:2026-W48" is "sending" after 1 attempt, counting "no readers yet"

  Scenario: The mail provider gives no answer for one reader, who is not mailed again
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When the mail provider takes the message to "bo" and its answer is lost, and the clock moves on to "2026-11-23T09:05:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And the issue "roundup:weekly:2026-W48" is "sent" after 1 attempt, counting "1 sent, 1 failed"

  Scenario: The email function stopped between asking the provider and writing the answer down
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When the email function stops right after "bo" is mailed, and the clock moves on to "2026-11-23T09:05:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And the issue "roundup:weekly:2026-W48" is "sent" after 1 attempt, counting "1 sent, 1 failed"

  Scenario: Every message fails, so the issue is failed and its Stories were not sent
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When the site's sending is paused, and the clock moves on to "2026-11-23T09:05:00Z"
    Then the issue "roundup:weekly:2026-W48" is "failed" after 1 attempt, counting "2 failed"
    And the issue "roundup:weekly:2026-W48" is recorded as having sent nothing
    When the clock moves on to "2026-11-23T12:00:00Z"
    Then the issue "roundup:weekly:2026-W48" is "failed" after 1 attempt, counting "2 failed"

  Scenario: The readers are the members when the issue goes out, less those who left or complained
    Given the clock moves on to "2026-11-18T15:00:00Z"
    And the readers "dee" confirmed the list "weekly"
    And the reader "bo" complained about an earlier message
    And "ryan" approves the issue "roundup:weekly:2026-W48"
    When the clock moves on to "2026-11-23T09:05:00Z"
    Then the readers "ann, dee" were each mailed "The weekly from Machines News, November 23" and nothing else
    And every message carries the reader's one-click unsubscribe

  Scenario: Nobody was on the list, so the issue is failed and says so
    Given the readers "ann, bo" unsubscribe from everything before the week begins
    And "ryan" approves the issue "roundup:weekly:2026-W48"
    When the clock moves on to "2026-11-23T09:05:00Z"
    Then nobody was mailed
    And the issue "roundup:weekly:2026-W48" is "failed" after 1 attempt, counting "no readers yet"
    And the attempt of "roundup:weekly:2026-W48" says "no confirmed reader was on the list for this issue"
    And the issue "roundup:weekly:2026-W48" is recorded as having sent nothing

  Scenario: The site's records cannot be written for a minute, and the next minute finishes
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When recording the Stories fails once, and the clock moves on to "2026-11-23T09:05:00Z"
    Then the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else
    And the issue "roundup:weekly:2026-W48" is recorded as having sent nothing
    When the site's email and flush functions run
    Then the issue "roundup:weekly:2026-W48" is recorded as having sent "agents-that-lie"
    And the readers "ann, bo" were each mailed "The weekly from Machines News, November 23" and nothing else

  Scenario: A bounce reported later changes the counts and nothing else
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    And the clock moves on to "2026-11-23T09:05:00Z"
    When the mail provider reports that the message to "bo" bounced
    And the site's email and flush functions run
    Then the issue "roundup:weekly:2026-W48" is "sent" after 1 attempt, counting "2 sent, 1 bounced"

  Scenario Outline: A site that does not send email this way is left as it was
    Given "ryan" approves the issue "roundup:weekly:2026-W48"
    When the clock moves on to "2026-11-23T09:05:00Z" on a site <site>
    Then nobody was mailed
    And the issue "roundup:weekly:2026-W48" is "ready" after 0 attempts, counting "no readers yet"

    Examples:
      | site                                       |
      | with no notifications plugin               |
      | whose function is from before this release |
