Feature: The router posts only recent items when its config sets postSinceHours
  A monitor can build up a long backlog of collected items while its decisions are held (Hacker News held about 13,000, and 852 old
  prediction requests). Lifting the hold must not post that whole backlog to the Cyclotron. A router config may set postSinceHours, a positive
  whole number of hours: the router then posts decisions for, and sends prediction requests of, only items observed within that many hours.
  It reads the routing index from that time onwards, so older items are never read, posted, deleted or made final; they simply keep their
  place. Without the setting nothing changes. Items already decided still deliver their References whatever their age, because delivering
  posts nothing to the Cyclotron.

  Scenario: A story observed 72 hours ago is not posted when the bound is 48 hours, and one observed 2 hours ago is
    Given a live router with one story observed 72 hours ago and one observed 2 hours ago
    And the router config sets postSinceHours to 48
    When the router runs now
    Then only the story observed 2 hours ago was posted to the Cyclotron
    And the story observed 72 hours ago is unchanged and has no route

  Scenario: Without the setting both stories are posted
    Given a live router with one story observed 72 hours ago and one observed 2 hours ago
    When the router runs now
    Then both stories were posted to the Cyclotron

  Scenario: An old prediction request is not posted when the bound is set
    Given a live router with a prediction request queued 72 hours ago and one queued 2 hours ago
    And the router config sets postSinceHours to 48
    When the email-references task runs
    Then only the prediction request queued 2 hours ago was posted and recorded on its Reference
    And the prediction request queued 72 hours ago still waits in its lane unchanged

  Scenario: An old story that was already decided still delivers its References
    Given a live router whose story observed 72 hours ago was decided and has one delivery still to make
    And the router config sets postSinceHours to 48
    When the router runs now
    Then the waiting delivery of the old story is made
    And the old story was not posted to the Cyclotron again

  Scenario: A bound that is not a positive whole number of hours is refused
    Given a router config with postSinceHours 0
    Then the router refuses the config naming postSinceHours

  Scenario: Every Cyclotron monitor's router config in Git bounds posting to 48 hours
    Given the router config files in Git
    Then every file with a cyclotron block sets postSinceHours to 48
