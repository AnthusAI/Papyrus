Feature: An every-item list holds its messages through its quiet hours and sends them in order afterwards
  An every-item list may name quiet hours: local hours, in its own time zone, in which nothing is sent to it. A message that is ready inside them waits, says so
  (waiting for quiet hours until the time they end) and is due at that time, not before. When they end the held messages go in the order the Stories went live,
  with the owner's spacing for the email account between them when one is set. Both settings are empty by default, and with neither a message goes the moment it is
  ready. The hours are counted on the list's local clock, so the day the clocks change still holds the same wall-clock hours. Combining held messages into one is not
  built: a reader who wants fewer messages chooses the daily summary. Nothing here sends a mail or reaches the network.

  Background:
    Given the site "mom" with its wake queue, its schedule group, its list settings and its announcement records
    And "ryan" is an admin and "ellie" is an editor
    And the site's agent policy has the lists at the rung "publish_auto"

  Scenario: A message made in the night waits until morning
    Given the every-item list "new-stories" with quiet hours from "22:00" until "07:00" in "America/New_York"
    When the clock reads "2026-11-17T04:00:00Z"
    And the Story "night-owl" goes live at 4 stars in the section "science"
    And the due email is sent at "2026-11-17T04:00:00Z"
    Then the email Delivery of "story-published:night-owl" is ready and waiting for "quiet hours" until "2026-11-17T12:00:00Z"
    And the email Delivery of "story-published:night-owl" is not due at "2026-11-17T11:59:00Z"
    And the email Delivery of "story-published:night-owl" is due at "2026-11-17T12:00:00Z"

  Scenario: Nothing goes out inside the quiet hours
    Given the every-item list "new-stories" with quiet hours from "22:00" until "07:00" in "America/New_York"
    When the clock reads "2026-11-17T04:00:00Z"
    And the Story "night-owl" goes live at 4 stars in the section "science"
    And the due email is sent at "2026-11-17T09:00:00Z"
    Then the due email step sent nothing
    And the email Delivery of "story-published:night-owl" has 0 attempts

  Scenario: A message made in the day goes at once
    Given the every-item list "new-stories" with quiet hours from "22:00" until "07:00" in "America/New_York"
    When the clock reads "2026-11-17T15:00:00Z"
    And the Story "daylight" goes live at 4 stars in the section "science"
    Then the email Delivery of "story-published:daylight" waits for nothing
    When the due email is sent at "2026-11-17T15:00:00Z"
    Then the email Delivery of "story-published:daylight" is sent

  Scenario: A list with no quiet hours sends at once, day or night
    Given the every-item list "new-stories" with a minimum of 3 stars
    When the clock reads "2026-11-17T04:00:00Z"
    And the Story "night-owl" goes live at 4 stars in the section "science"
    Then the email Delivery of "story-published:night-owl" waits for nothing
    When the due email is sent at "2026-11-17T04:00:00Z"
    Then the email Delivery of "story-published:night-owl" is sent

  Scenario: Three held messages go in order when the quiet hours end, with the owner's spacing between them
    Given the every-item list "new-stories" with quiet hours from "22:00" until "07:00" in "America/New_York"
    And the owner sets the email spacing of "mom-sending" to 30 minutes
    When the clock reads "2026-11-17T04:00:00Z"
    And the Story "first-light" goes live at 4 stars in the section "science"
    And the due email is sent at "2026-11-17T04:00:00Z"
    And the clock reads "2026-11-17T05:00:00Z"
    And the Story "second-wind" goes live at 5 stars in the section "science"
    And the due email is sent at "2026-11-17T05:00:00Z"
    And the clock reads "2026-11-17T06:00:00Z"
    And the Story "third-tide" goes live at 3 stars in the section "science"
    And the due email is sent at "2026-11-17T06:00:00Z"
    And the due email is sent at "2026-11-17T12:00:00Z"
    Then the emails sent so far are "first-light"
    And the email Delivery of "story-published:second-wind" is ready and waiting for "post spacing" until "2026-11-17T12:30:00Z"
    When the due email is sent at "2026-11-17T12:30:00Z"
    Then the emails sent so far are "first-light, second-wind"
    When the due email is sent at "2026-11-17T13:00:00Z"
    Then the emails sent so far are "first-light, second-wind, third-tide"

  Scenario: With no spacing the held messages go together, still in order
    Given the every-item list "new-stories" with quiet hours from "22:00" until "07:00" in "America/New_York"
    When the clock reads "2026-11-17T04:00:00Z"
    And the Story "first-light" goes live at 4 stars in the section "science"
    And the due email is sent at "2026-11-17T04:00:00Z"
    And the clock reads "2026-11-17T05:00:00Z"
    And the Story "second-wind" goes live at 5 stars in the section "science"
    And the due email is sent at "2026-11-17T05:00:00Z"
    And the due email is sent at "2026-11-17T12:00:00Z"
    Then the emails sent so far are "first-light, second-wind"

  Scenario: The day the clocks change still holds the same local hours
    Given the every-item list "new-stories" with quiet hours from "22:00" until "07:00" in "America/New_York"
    When the clock reads "2026-11-01T03:00:00Z"
    And the Story "long-night" goes live at 4 stars in the section "science"
    And the due email is sent at "2026-11-01T03:00:00Z"
    Then the email Delivery of "story-published:long-night" is ready and waiting for "quiet hours" until "2026-11-01T12:00:00Z"

  Scenario: A message that two lists carry waits for the longest of their quiet hours
    Given the every-item list "new-stories" with quiet hours from "22:00" until "07:00" in "America/New_York"
    And the every-item list "science-only" for the section "science" with quiet hours from "23:00" until "08:00" in "America/New_York"
    When the clock reads "2026-11-17T04:30:00Z"
    And the Story "night-owl" goes live at 4 stars in the section "science"
    And the due email is sent at "2026-11-17T04:30:00Z"
    Then the email Delivery of "story-published:night-owl" is ready and waiting for "quiet hours" until "2026-11-17T13:00:00Z"

  Scenario Outline: Quiet hours that say nothing clear are refused
    When ryan saves the every-item list "new-stories" with quiet hours <hours>
    Then the list settings are refused with "<words>"

    Examples:
      | hours                                         | words                                  |
      | from "22:00" until "22:00" in "America/New_York" | starts and ends at the same time       |
      | from "25:00" until "07:00" in "America/New_York" | must be a local time of day            |
      | from "22:00" until "07:00" in "Mars/Olympus"     | must be a time zone name               |

  Scenario: A periodic list has no quiet hours
    When ryan saves the daily list "daily" with quiet hours from "22:00" until "07:00" in "America/New_York"
    Then the list settings are refused with "is for an every-item list"
