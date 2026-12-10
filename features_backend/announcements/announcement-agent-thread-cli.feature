Feature: An agent drafts and schedules an X thread for a person from the command line
  An agent signed in as a person runs `papyrus announcements threads create`, `show-thread`, `save-thread`, `preview-delivery` and `schedule` for that person, and each change is recorded as
  that person's agent. start-thread prints the new Delivery's id, so the agent needs no lookup. There is still one announcement per Story: a Story already announced on X, or whose
  announcement was withdrawn, is refused. Scheduling never changes whether a Delivery goes out: that is the publication's review.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the site announces Articles and Posts rated 5 stars, with announcements On

  Scenario: An agent drafts a thread for a published Story that nobody announced, edits it and schedules it
    Given the announce agent may act without a person's release
    And a published 3-star Article "slow-water" with three illustrations that nobody announced
    When an AI agent types "papyrus announcements threads create slow-water --agent Claude" for the person
    Then the answer prints the new Delivery's id
    And the Story's X line lists that Delivery
    When the agent reads the thread and writes its lead
    And the agent saves it, previews it and schedules it for "2026-12-14T14:00:00Z"
    Then each step succeeded
    And the thread is the Story's one X Delivery and was started and scheduled by the person's agent

  Scenario Outline: What review does with a thread an agent scheduled is the same as for a thread a person scheduled
    Given <policy>
    And an unpublished 5-star Article "slow-water" with three illustrations
    When an AI agent types "papyrus announcements threads create slow-water --agent Claude" for the person
    Then the answer prints the new Delivery's id
    When the agent reads the thread and writes its lead
    And the agent saves it, previews it and schedules it for "2026-12-14T14:00:00Z"
    Then each step succeeded
    When the Article is published
    And the clock reads "2026-12-14T15:00:00Z"
    And the deliver side sends what is due
    Then <outcome>

    Examples:
      | policy                                         | outcome                                                                     |
      | the announce agent may act without a person's release | exactly one event was handed to the X channel under the Delivery's first attempt id |
      | the announce agent is at the rung "prepare"    | nothing was handed to the X channel                                         |

  Scenario: An agent cannot start a second thread for a Story already announced on X
    Given the announce agent may act without a person's release
    And a 5-star Article with three illustrations is published
    And the deliver side sends the X Delivery
    And Caducus posts it for $0.20
    And the deliver side reads what Caducus recorded
    When an AI agent types "papyrus announcements threads create SAME --agent Claude" for the person
    Then the agent's command is refused saying "already announced on X at"

  Scenario: An agent cannot start a thread for a Story whose announcement was withdrawn
    Given the announce agent may act without a person's release
    And a 5-star Article with three illustrations is published
    And a person withdraws the X Delivery
    When an AI agent types "papyrus announcements threads create SAME --agent Claude" for the person
    Then the agent's command is refused saying "was withdrawn"
