Feature: A Delivery under soft review posts by itself at its scheduled time
  The owner's goal (Ryan, 2026-11-22): "The announcement is automatically created and scheduled. I might intervene and tweak it before it automatically posts on
  that schedule, or I might not. This needs to be configurable, since many sites will require human approval before posting."

  A Delivery is drafted with an edit window (the editWindows setting): it may go at its release time and locks for the send at its lock time. Its earliest
  pending time has a follow-up timer, whose wake carries the site's public address so the run can check the Story's link. When the timer fires, the runner
  starts the engine's procedure deliver_due with no adopted agent; only the site's pause
  stops it. The run reads the Delivery again, raises the lock when its time has come and sends what is due through the announce agent's own deliver steps, with
  their guards. Under soft review a Delivery nobody acted on is approved by the policy and posts; a person's edit before the lock is what posts; a person's stop
  before the lock means nothing posts. Under hard review the lock time with no approval raises one flag for a person and posts nothing.

  Background:
    Given a site backend with the published procedure "deliver_due"
    And X announcements are On for the account "mom" with a budget of $10.00
    And the site's Deliveries set follow-up timers

  Scenario: A soft Delivery posts at its lock time with nobody acting
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    Then the Delivery's timer is set for "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run was acted with the reason "sent" and names no responsibility and no rung
    And the Delivery was approved by the policy at "2026-11-22T10:00:00Z" and locked with version 1
    And Caducus was handed the drafted words
    And the Delivery has no timer

  Scenario: A lock before the release locks first and posts at the release
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, locked at "2026-11-22T09:50:00Z" and released at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T09:50:00Z" arrives and each wake reaches the runner
    Then the deliver run was acted with the reason "locked" and names no responsibility and no rung
    And the Delivery's timer is set for "2026-11-22T10:00:00Z"
    And Caducus was handed nothing
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run was acted with the reason "sent" and names no responsibility and no rung
    And Caducus was handed the drafted words

  Scenario: A person's edit before the lock posts the edited words
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the person "ada" saves the words "Edited by a person.\n\nhttps://machines.example/s" over version 1 through the announcements write door at "2026-11-22T09:30:00Z"
    And the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run was acted with the reason "sent" and names no responsibility and no rung
    And the Delivery was approved by the policy at "2026-11-22T10:00:00Z" and locked with version 2
    And Caducus was handed the words "Edited by a person.\n\nhttps://machines.example/s"

  Scenario: A person's stop before the lock posts nothing
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the person "ada" withdraws the Delivery at "2026-11-22T09:30:00Z"
    And the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run says nothing to do with the reason "not_waiting"
    And Caducus was handed nothing
    And the Delivery is "withdrawn"

  Scenario: A person's change to hard review before the lock waits for a person
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the person "ada" changes the Delivery's review to "hard" through the announcements write door at "2026-11-22T09:30:00Z"
    And the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run asked a person with the reason "waiting_for_person"
    And Caducus was handed nothing

  Scenario: A hard Delivery at its lock time with no approval raises one flag and posts nothing
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "hard" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run asked a person with the reason "waiting_for_person"
    And exactly one flag is open for the Delivery
    And Caducus was handed nothing
    And the Delivery is still due at "2026-11-22T10:00:00Z"
    When the hygiene agent sends the Delivery's wake again with its timer's key
    Then exactly one flag is open for the Delivery
    And Caducus was handed nothing

  Scenario: A hard Delivery a person approved before the lock posts at its time
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "hard" review, released and locked at "2026-11-22T10:00:00Z"
    When the person "ada" releases the Delivery through the announcements write door at "2026-11-22T09:30:00Z"
    And the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run was acted with the reason "sent" and names no responsibility and no rung
    And Caducus was handed the drafted words

  Scenario: A run that loses the Delivery's row to another writer reads it again and sends once
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    And another writer changes the Delivery just as the run opens its attempt
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run was acted with the reason "sent" and names no responsibility and no rung
    And Caducus was handed the drafted words

  Scenario: A run that loses the Delivery to another run's attempt leaves it to that run and does not fail
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    And another run opens the Delivery's attempt just as this run opens its own
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the deliver run did not fail
    And Caducus was handed nothing

  Scenario: A deliver wake for a moved time does nothing
    Given an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    And its timer fired at "2026-11-22T10:00:00Z" and the wake waits on the queue
    When the Delivery's release moves to "2026-11-22T11:00:00Z" before the wake runs
    And the wake on the queue reaches the runner at "2026-11-22T10:00:00Z"
    Then the deliver run says nothing to do with the reason "not_waiting"
    And Caducus was handed nothing
    And the Delivery's timer is set for "2026-11-22T11:00:00Z"

  Scenario: A paused site sends nothing
    Given an admin paused the site because "Incident"
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then no procedure ran
    And the deliver run says nothing to do with the reason "paused"
    And Caducus was handed nothing
    And the Delivery is still due at "2026-11-22T10:00:00Z"

  Scenario: Paused announcements send nothing: Caducus's guard refuses the post
    Given the owner paused announcements
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    And Caducus runs its x queue and the deliver side reads what it recorded
    Then the Delivery is blocked with the reason "paused"
    And nothing was posted to X

  Scenario: The budget guard still holds
    Given $9.90 is already spent on X this cycle
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    And Caducus runs its x queue and the deliver side reads what it recorded
    Then the Delivery is blocked with the reason "budget reached"
    And nothing was posted to X
    And announcements are paused because the budget was reached

  Scenario: A Delivery the copy edit held at sending goes again when a person releases it
    Given the Delivery links to "https://machines.example/articles/who-benefits-from-an-ai-cryptography-scare/?utm_source=x&utm_medium=social&utm_campaign=announcement"
    And the site's sitemap lists "/articles/who-benefits-from-an-ai-cryptography-scare/" for Story "who-benefits-from-an-ai-cryptography-scare" and its page answers HTTP 200
    And the copy edit holds the words with the problem "Name who did what."
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the Delivery is held by the copy edit
    And Caducus was handed nothing
    When the person "ada" releases the Delivery through the announcements write door at "2026-11-22T10:30:00Z"
    Then the Delivery is ready and approved and has a time for its next attempt

  Scenario: A guessed security path is stopped when the sitemap publishes a different route
    Given the Delivery links to "https://machines.example/security/who-benefits-from-an-ai-cryptography-scare.html?utm_source=x&utm_medium=social&utm_campaign=announcement"
    And the site's sitemap lists "/articles/who-benefits-from-an-ai-cryptography-scare/" for Story "who-benefits-from-an-ai-cryptography-scare" and its page answers HTTP 404
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the Delivery is blocked because its post URL is not the canonical Story URL
    And Caducus was handed nothing

  Scenario: A canonical Story page that answers 404 is stopped before handoff
    Given the Delivery links to "https://machines.example/articles/who-benefits-from-an-ai-cryptography-scare/?utm_source=x&utm_medium=social&utm_campaign=announcement"
    And the site's sitemap lists "/articles/who-benefits-from-an-ai-cryptography-scare/" for Story "who-benefits-from-an-ai-cryptography-scare" and its page answers HTTP 404
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the Delivery is blocked because its published page answered HTTP 404
    And Caducus was handed nothing

  Scenario: A canonical Story and its share image are read before the post is handed to X
    Given the Delivery links to "https://machines.example/articles/who-benefits-from-an-ai-cryptography-scare/?utm_source=x&utm_medium=social&utm_campaign=announcement"
    And the site's sitemap lists "/articles/who-benefits-from-an-ai-cryptography-scare/" for Story "who-benefits-from-an-ai-cryptography-scare" and its page answers HTTP 200
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    Then the Delivery is sending
    And Caducus was handed the canonical Story URL

  Scenario: Guard checks the locked text even when a person edits after the sender's initial read
    Given the Delivery links to "https://machines.example/articles/who-benefits-from-an-ai-cryptography-scare/?utm_source=x&utm_medium=social&utm_campaign=announcement"
    And the site's sitemap lists "/articles/who-benefits-from-an-ai-cryptography-scare/" for Story "who-benefits-from-an-ai-cryptography-scare" and its page answers HTTP 200
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When a pre-lock edit switches to the stale security link between the run's first read and the attempt lock
    Then the attempt is locked to the second version
    And the Delivery is blocked because its post URL is not the canonical Story URL
    And Caducus was handed nothing

  Scenario: Recovering an attempt with no Caducus record checks the page before submitting
    Given the Delivery links to "https://machines.example/articles/who-benefits-from-an-ai-cryptography-scare/?utm_source=x&utm_medium=social&utm_campaign=announcement"
    And the site's sitemap lists "/articles/who-benefits-from-an-ai-cryptography-scare/" for Story "who-benefits-from-an-ai-cryptography-scare" and its page answers HTTP 404
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When a sender opens a locked attempt but stops before handing it over
    And the sender settles the attempt
    Then the Delivery is blocked because its published page answered HTTP 404
    And Caducus was handed nothing
    And the published page was checked exactly once

  Scenario: An attempt with a Caducus record is settled without fetching the page again
    Given the Delivery links to "https://machines.example/articles/who-benefits-from-an-ai-cryptography-scare/?utm_source=x&utm_medium=social&utm_campaign=announcement"
    And the site's sitemap lists "/articles/who-benefits-from-an-ai-cryptography-scare/" for Story "who-benefits-from-an-ai-cryptography-scare" and its page answers HTTP 200
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    When the time "2026-11-22T10:00:00Z" arrives and each wake reaches the runner
    And Caducus runs its x queue and the deliver side reads what it recorded
    Then Caducus was handed the canonical Story URL
    And the published page was checked exactly once

  Scenario: An elapsed budget wait cannot bypass the published page check
    Given the Delivery links to "https://machines.example/articles/who-benefits-from-an-ai-cryptography-scare/?utm_source=x&utm_medium=social&utm_campaign=announcement"
    And the site's sitemap lists "/articles/who-benefits-from-an-ai-cryptography-scare/" for Story "who-benefits-from-an-ai-cryptography-scare" and its page answers HTTP 404
    And an X Delivery drafted at "2026-11-22T09:00:00Z" under "soft" review, released and locked at "2026-11-22T10:00:00Z"
    And a previous attempt was refused by the budget with a new attempt due an hour later
    When the time "2026-11-22T11:00:00Z" arrives and each wake reaches the runner
    Then the Delivery is blocked because its published page answered HTTP 404
    And Caducus was handed nothing
    And the published page was checked exactly once
