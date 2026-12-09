Feature: Post spacing on one account
  The owner of a publication may ask for time between one post and the next on one channel account, so a run of announcements does not land as a burst. It is an owner
  setting in the announcement settings, by account, and it is empty by default: an account with no spacing posts as soon as a Delivery is due. When spacing is set, the
  one worker for that account holds the next post until the spacing has passed since the account's last post. The held Delivery keeps its place: it stays ready, says
  that it waits for post spacing, and names the time the spacing ends, and it goes like any other wait once that time has come. Spacing is about the account, so another
  account is never held by it.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-11-17T09:00:00Z"
    And the Story "slow-water" is at version 3
    And the Story "tide-pools" is at version 1
    And the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:00:00Z" and these Deliveries
      | channel | account  | approval | text        |
      | x       | handle-1 | none     | First words |
      | x       | handle-2 | none     | Other words |
    And the decision "story-published:tide-pools" of kind "story_published" is made for the Story "tide-pools" with a release time "2026-11-17T09:00:00Z" and these Deliveries
      | channel | account  | approval | text         |
      | x       | handle-1 | none     | Second words |

  Scenario: With no spacing set, the next post goes as soon as it is due
    Given one worker serves the channel "x" account "handle-1"
    When the worker sends the Delivery of "story-published:slow-water" for "x" "handle-1"
    And the worker sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the Delivery of "story-published:slow-water" for "x" "handle-1" is "sent"
    And the Delivery of "story-published:tide-pools" for "x" "handle-1" is "sent"

  Scenario: With spacing set, the next post is held until the spacing has passed
    Given one worker serves the channel "x" account "handle-1" with post spacing of 30 minutes
    When the worker sends the Delivery of "story-published:slow-water" for "x" "handle-1"
    And the clock reads "2026-11-17T09:10:00Z"
    And the worker sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the call is refused saying "waiting for post spacing until 2026-11-17T09:30:00Z"
    And the Delivery of "story-published:tide-pools" for "x" "handle-1" is "ready"
    And the Delivery of "story-published:tide-pools" for "x" "handle-1" has 0 attempts
    And the Delivery of "story-published:tide-pools" for "x" "handle-1" is waiting for "post spacing" until "2026-11-17T09:30:00Z"
    And exactly 1 post was made

  Scenario: The held post goes once the spacing has passed
    Given one worker serves the channel "x" account "handle-1" with post spacing of 30 minutes
    When the worker sends the Delivery of "story-published:slow-water" for "x" "handle-1"
    And the clock reads "2026-11-17T09:10:00Z"
    And the worker sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    And the clock reads "2026-11-17T09:29:59Z"
    And the worker sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the call is refused saying "waiting for post spacing"
    When the clock reads "2026-11-17T09:30:00Z"
    And the worker sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the Delivery of "story-published:tide-pools" for "x" "handle-1" is "sent"
    And the Delivery of "story-published:tide-pools" for "x" "handle-1" waits for nothing
    And exactly 2 posts were made

  Scenario: Spacing is measured from the last post, so a later post waits again
    Given one worker serves the channel "x" account "handle-1" with post spacing of 30 minutes
    When the worker sends the Delivery of "story-published:slow-water" for "x" "handle-1"
    And the clock reads "2026-11-17T09:30:00Z"
    And the worker sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the Delivery of "story-published:tide-pools" for "x" "handle-1" is "sent"

  Scenario: Spacing on one account never holds another account
    Given one worker serves the channel "x" account "handle-1" with post spacing of 30 minutes
    And one worker serves the channel "x" account "handle-2" with post spacing of 30 minutes
    When the worker for "x" "handle-1" sends the Delivery "x" "handle-1"
    And the clock reads "2026-11-17T09:05:00Z"
    And the worker for "x" "handle-2" sends the Delivery "x" "handle-2"
    Then the Delivery "x" "handle-2" is "sent"

  Scenario: A post whose outcome is not known yet still holds the next one
    Given one worker serves the channel "x" account "handle-1" with post spacing of 30 minutes
    And an attempt is opened for the Delivery of "story-published:slow-water" for "x" "handle-1" and the worker dies before the call
    When the clock reads "2026-11-17T09:10:00Z"
    And the worker sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the call is refused saying "waiting for post spacing"

  Scenario: A post that was refused is not a post, so it does not hold the next one
    Given one worker serves the channel "x" account "handle-1" with post spacing of 30 minutes
    And the channel answers the next new event with "failed" and "duplicate content"
    When the worker sends the Delivery of "story-published:slow-water" for "x" "handle-1"
    And the worker sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the Delivery of "story-published:tide-pools" for "x" "handle-1" is "sent"

  Scenario: Posts held until the same time go in the order they were released
    Given the clock reads "2026-11-17T09:01:00Z"
    And the decision "story-published:slow-water:first" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T08:58:00Z" and these Deliveries
      | channel | account  | approval | text        |
      | x       | handle-1 | none     | Older words |
    And the clock reads "2026-11-17T09:02:00Z"
    And the decision "story-published:tide-pools:second" of kind "story_published" is made for the Story "tide-pools" with a release time "2026-11-17T08:59:00Z" and these Deliveries
      | channel | account  | approval | text        |
      | x       | handle-1 | none     | Newer words |
    And one worker serves the channel "x" account "handle-1" with post spacing of 30 minutes
    And one X runner serves the account "handle-1" with post spacing of 30 minutes and a due index that lists the later release first
    When the worker sends the Delivery of "story-published:slow-water" for "x" "handle-1"
    And the clock reads "2026-11-17T09:10:00Z"
    And the runner sends what is due
    Then the Delivery of "story-published:tide-pools:second" for "x" "handle-1" is waiting for "post spacing" until "2026-11-17T09:32:00Z"
    And the Delivery of "story-published:slow-water:first" for "x" "handle-1" is waiting for "post spacing" until "2026-11-17T09:32:00Z"
    When the clock reads "2026-11-17T09:32:00Z"
    And the runner sends what is due
    Then the Delivery of "story-published:slow-water:first" for "x" "handle-1" is "sent"
    And the Delivery of "story-published:tide-pools:second" for "x" "handle-1" is "ready"
    And exactly 3 posts were made

  Scenario: Two Deliveries released in the same slot never post together, even when a newer Delivery posted long before
    Given the clock reads "2026-11-17T09:01:00Z"
    And the decision "story-published:slow-water:older-post" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-16T20:00:00Z" and these Deliveries
      | channel | account  | approval | text         |
      | x       | handle-1 | none     | Posted words |
    And the Delivery of "story-published:slow-water:older-post" for "x" "handle-1" posted at "2026-11-16T21:00:00Z"
    And one X runner serves the account "handle-1" with post spacing of 30 minutes
    And one worker serves the channel "x" account "handle-1" with post spacing of 30 minutes
    When the clock reads "2026-11-17T09:10:00Z"
    And the runner sends what is due
    Then the Delivery of "story-published:slow-water" for "x" "handle-1" is "sent"
    And the Delivery of "story-published:tide-pools" for "x" "handle-1" is waiting for "post spacing" until "2026-11-17T09:40:00Z"
    And the Delivery of "story-published:slow-water" for "x" "handle-2" is "sent"
    And exactly 2 posts were made
    When the clock reads "2026-11-17T09:39:59Z"
    And the runner sends what is due
    Then the Delivery of "story-published:tide-pools" for "x" "handle-1" is "ready"
    And exactly 2 posts were made
    When the clock reads "2026-11-17T09:40:00Z"
    And the runner sends what is due
    Then the Delivery of "story-published:tide-pools" for "x" "handle-1" is "sent"
    And exactly 3 posts were made

  Scenario: A publication's featured group keeps its own clock without holding other announcements for 12 hours
    Given the Story "slow-water" has distribution tier "featured"
    And the Story "tide-pools" has distribution tier "routine"
    And the decision "story-published:slow-water:second" of kind "story_published" is made for the Story "slow-water" with a release time "2026-11-17T09:02:00Z" and these Deliveries
      | channel | account  | approval | text                 |
      | x       | handle-1 | none     | Second feature words |
    And one X runner serves the account "handle-1" with a 60-minute gap and a 720-minute featured group
    When the X runner sends the Delivery of "story-published:slow-water" for "x" "handle-1"
    And the clock reads "2026-11-17T09:59:59Z"
    And the X runner sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the Delivery of "story-published:tide-pools" for "x" "handle-1" is waiting for "post spacing" until "2026-11-17T10:00:00Z"
    When the clock reads "2026-11-17T10:00:00Z"
    And the X runner sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the Delivery of "story-published:tide-pools" for "x" "handle-1" is "sent"
    When the X runner sends the Delivery of "story-published:slow-water:second" for "x" "handle-1"
    Then the Delivery of "story-published:slow-water:second" for "x" "handle-1" is waiting for "post spacing" until "2026-11-17T21:00:00Z"
    And exactly 2 posts were made
    When the clock reads "2026-11-17T21:00:00Z"
    And the X runner sends the Delivery of "story-published:slow-water:second" for "x" "handle-1"
    Then the Delivery of "story-published:slow-water:second" for "x" "handle-1" is "sent"
    And exactly 3 posts were made

  Scenario: Two runners on one account share the featured group clock and never both post a featured announcement
    Given the Story "slow-water" has distribution tier "featured"
    And the Story "tide-pools" has distribution tier "featured"
    And one X runner serves the account "handle-1" with a 60-minute gap and a 720-minute featured group
    And a second X runner serves the same account with the same pacing
    When the X runner sends the Delivery of "story-published:slow-water" for "x" "handle-1"
    And the second X runner sends the Delivery of "story-published:tide-pools" for "x" "handle-1"
    Then the Delivery of "story-published:slow-water" for "x" "handle-1" is "sent"
    And the Delivery of "story-published:tide-pools" for "x" "handle-1" is waiting for "post spacing" until "2026-11-17T21:00:00Z"
    And exactly 1 posts were made

  Scenario: One pass over due featured announcements posts one per group window, and an account with no policy is not held
    Given the Story "slow-water" has distribution tier "featured"
    And the Story "tide-pools" has distribution tier "featured"
    And one X runner serves the account "handle-1" with a 60-minute gap and a 720-minute featured group
    When the runner sends what is due
    Then exactly 2 posts were made
    And the Delivery of "story-published:slow-water" for "x" "handle-2" is "sent"
    And one of the Deliveries of "story-published:slow-water" and "story-published:tide-pools" for "x" "handle-1" is "sent" and the other is waiting for "post spacing" until "2026-11-17T21:00:00Z"
