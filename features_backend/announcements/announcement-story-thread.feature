Feature: The X thread is written with the article, and a Story is never announced on X twice
  A multi-post X thread is a person's work (Ryan, 2026-12-09). Once the article draft exists the editor writes the thread on the same Story, before it publishes: the posts, the pictures from
  the article's illustrations with their alt text, and the time it goes out. It is stored as the Story's X Delivery, a draft made by the person, on the Story's one Announcement. When the Story
  publishes the announce agent finds that Delivery and uses it as the one X announcement, released at the editor's time under the publication's review, whatever the Story's rating; it
  drafts nothing for X. With no thread, the automation does what it already did: one single post for an Article at 5 stars. The machine never drafts a thread. One Announcement for each Story
  and channel, so in every order of events there is exactly one X announcement, never two. Nothing here reaches X: the channel is a stand-in that behaves as the Caducus contract says.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles and Posts rated 5 stars, with announcements On

  Scenario: A thread written before publish is the one announcement and goes out once, at the time the editor set
    Given a person wrote a thread with a text-only summary after the first picture before the Article was published
    And the Story has exactly one Announcement and one live X Delivery, a draft a person wrote
    And the person sets the thread to go out at "2026-11-13T12:00:00Z"
    When the Article is published
    Then the Story has exactly one Announcement and one live X Delivery, the thread a person wrote
    And the model was never asked to draft anything
    And the X Delivery reads "Ready"
    When the deliver side sends what is due
    Then nothing was handed to the X channel
    When the clock reads "2026-11-13T12:00:00Z"
    And the deliver side sends what is due
    Then exactly one event was handed to the X channel under the Delivery's first attempt id
    And that event holds the thread's 6 posts in order, the last carrying the Article's link
    And the Story has exactly one Announcement and one live X Delivery, the thread a person wrote

  Scenario: With no thread written the automation makes one single post, as before
    When a 5-star Article with three illustrations is published
    Then the Story has exactly one Announcement and one live X Delivery, the single post
    And the X Delivery is one post with no thread plan
    And the model was asked for one post

  Scenario: A 3-star Story with a hand-written thread still sends it
    Given a person wrote a thread with a text-only summary after the first picture before the 3-star Article was published
    When the Article is published
    Then the Story has exactly one Announcement and one live X Delivery, the thread a person wrote
    When the deliver side sends what is due
    Then exactly one event was handed to the X channel under the Delivery's first attempt id
    And that event holds the thread's 6 posts in order, the last carrying the Article's link

  Scenario: A 3-star Story with no thread written is not announced
    When a 3-star Article with three illustrations is published
    Then the Story has no X Delivery
    And the model was never asked to draft anything

  Scenario: The machine never drafts a thread, however many illustrations the article has
    When a 5-star Article with three illustrations is published
    Then the Story has exactly one Announcement and one live X Delivery, the single post
    And the model was asked for one post
    And the X Delivery is one post with no thread plan

  Scenario: A thread written after the automatic single post was drafted replaces it, so exactly one post goes out
    Given a 5-star Article with three illustrations is published
    And the Story has exactly one Announcement and one live X Delivery, the single post
    When a person writes a thread for that Article with a text-only summary after the first picture
    Then the Story has exactly one Announcement and one live X Delivery, the thread a person wrote
    And the single post is superseded by the thread and can no longer send
    When the deliver side sends what is due
    Then exactly one event was handed to the X channel under the Delivery's first attempt id
    And that event holds the thread's 6 posts in order, the last carrying the Article's link

  Scenario: A thread is refused once the automatic single post went out
    Given a 5-star Article with three illustrations is published
    And the deliver side sends the X Delivery
    And Caducus posts it for $0.20
    And the deliver side reads what Caducus recorded
    When a person writes a thread for that Article with a text-only summary after the first picture
    Then the thread is refused saying "already announced on X at"
    And the thread refusal also says "a thread would be a second announcement"
    And the Story has exactly one Announcement and one live X Delivery, the single post
    And the X Delivery reads "Sent"

  Scenario: A thread is refused once a person withdrew the announcement
    Given a 5-star Article with three illustrations is published
    And a person withdraws the X Delivery
    When a person writes a thread for that Article with a text-only summary after the first picture
    Then the thread is refused saying "was withdrawn"
    And the Story has exactly one Announcement and one live X Delivery, the single post

  Scenario: A Story that already has a thread draft is edited, never given a second thread
    Given a person wrote a thread with a text-only summary after the first picture before the Article was published
    When a person writes a thread for that Article with a text-only summary after the first picture
    Then the thread is refused saying "already has a thread draft"
    And the Story has exactly one Announcement and one live X Delivery, a draft a person wrote

  Scenario: An agent writes a thread for the person it acts for and it is recorded as their agent
    Given a 5-star Article that is not published yet
    When an AI agent writes a thread for that Article on behalf of a person
    Then the Story has exactly one Announcement and one live X Delivery, a draft a person wrote
    And the thread was started by the person via their agent

  Scenario: An agent with no person behind it cannot write a thread
    Given a 5-star Article that is not published yet
    When an AI agent with no signed-in person writes a thread for that Article
    Then the thread is refused as "human_required"
    And the Story has no X Delivery

  Scenario: The thread starts with only the Story's link, and the editor writes the posts before it
    Given a 5-star Article that is not published yet
    When a person starts the thread for that Article
    Then the Story has exactly one Announcement and one live X Delivery, a draft a person wrote
    And the thread so far is one post, the link post, with the Article's tagged link
    When the Article is published
    Then the X Delivery reads "Draft"
    And the announce agent said the thread is not finished
    And the Story has exactly one Announcement and one live X Delivery, a draft a person wrote
    When the deliver side sends what is due
    Then nothing was handed to the X channel

  Scenario: Publish, publish again, a corrected version, and the announce agent waking twice make one announcement
    Given a person wrote a thread with a text-only summary after the first picture before the Article was published
    When the Article is published
    And the Article is published again
    And a corrected version of the Article is published
    And the announce agent wakes again for the Article
    And the announce agent wakes again for the Article
    Then the Story has exactly one Announcement and one live X Delivery, the thread a person wrote
    And the model was never asked to draft anything
    When the deliver side sends what is due
    And the deliver side sends what is due
    Then exactly one event was handed to the X channel under the Delivery's first attempt id
    When Caducus posts it for $0.31
    And the deliver side reads what Caducus recorded
    And the announce agent wakes again for the Article
    And the deliver side sends what is due
    Then the X Delivery reads "Sent"
    And exactly one event was handed to the X channel under the Delivery's first attempt id
    And the Story has exactly one Announcement and one live X Delivery, the thread a person wrote

  Scenario: Publish, publish again, a corrected version, and the agent waking twice make one single post
    When a 5-star Article with three illustrations is published
    And the Article is published again
    And a corrected version of the Article is published
    And the announce agent wakes again for the Article
    And the announce agent wakes again for the Article
    Then the Story has exactly one Announcement and one live X Delivery, the single post
    And the model was asked for one post
    When the deliver side sends what is due
    And the deliver side sends what is due
    Then exactly one event was handed to the X channel under the Delivery's first attempt id

  Scenario: A thread written after its Story published goes out at its time under the publication's review
    When a 3-star Article with three illustrations is published
    And a person starts the thread for that Article
    Then the thread is a draft that waits for its first complete save
    When the person saves the thread with a text-only summary after the first picture
    Then the X Delivery is ready under the review the publication's policy gives
    And the Story has exactly one Announcement and one live X Delivery, the thread a person wrote
    When the person moves the thread to "2026-11-13T12:00:00Z"
    And the deliver side sends what is due
    Then nothing was handed to the X channel
    When the clock reads "2026-11-13T12:00:00Z"
    And the deliver side sends what is due
    Then exactly one event was handed to the X channel under the Delivery's first attempt id
    And the Story has exactly one Announcement and one live X Delivery, the thread a person wrote

  Scenario: A published Story's thread under a policy that asks a person to release it is ready and waits for that person
    Given the announce agent is at the rung "prepare"
    When a 3-star Article with three illustrations is published
    And a person writes a thread for that Article with a text-only summary after the first picture
    Then the X Delivery is ready under the review the publication's policy gives
    And the X Delivery waits for a person to release it
    When the clock reads "2026-11-14T12:00:00Z"
    And the deliver side sends what is due
    Then nothing was handed to the X channel

  Scenario: A published Story's thread whose review cannot be read here stays a draft and says why
    Given the publication's review cannot be read where the thread is saved
    When a 3-star Article with three illustrations is published
    And a person writes a thread for that Article with a text-only summary after the first picture
    Then the Story has exactly one Announcement and one live X Delivery, a draft a person wrote
    And the thread start says "The publication's review cannot be read here"
