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

  # PPY-f20ac2, PPY-002ba6, PPY-cea7f5: the first agent thread on Machines on Machines. The Article lives in the section ai-safety, but the site serves Articles at /articles/<slug>/,
  # its cover is a front matter picture with a Night version and alt text, and its three figures are image directives written over several lines, each with a dark version.

  Scenario: An agent writes the whole thread for a published Article, with the Article's real address, its cover and its figures, and the preview passes
    Given a published 4-star Article "who-slows" in the section "ai-safety" that the site serves at "/articles/who-slows/", with a cover and three figures in light and dark
    When an AI agent types "papyrus announcements threads create who-slows --agent Claude" for the person
    Then the answer prints the new Delivery's id
    And the thread's link is "https://machines.example/articles/who-slows/" with the announcement's tags
    When the agent reads the thread
    Then the thread document's link is "https://machines.example/articles/who-slows/" with the announcement's tags
    And the thread document lists the cover and the three figures, each with its dark version and its alt text
    When the agent replaces every post with a lead, the cover, a figure and the link last, and saves it as "Claude"
    Then the save succeeded and the new version is recorded as "ellie via cli (Claude)"
    And the saved thread's first post is the agent's lead and only its last post carries the link
    And the saved thread's pictures are the cover and the figure, each with its dark version
    When the agent previews the thread
    Then the preview passes with every check of the whole thread passed

  Scenario: The link post a thread starts with is nobody's pin, so the agent's save replaces it
    Given a published 4-star Article "who-slows" in the section "ai-safety" that the site serves at "/articles/who-slows/", with a cover and three figures in light and dark
    When an AI agent types "papyrus announcements threads create who-slows --agent Claude" for the person
    Then the thread's one post is the link, recorded as the machine's and not pinned

  Scenario: An agent repairs a thread started before the fix, whose link post was pinned as a person's and whose link was the section address
    Given a published 4-star Article "who-slows" in the section "ai-safety" that the site serves at "/articles/who-slows/", with a cover and three figures in light and dark
    And its thread was started by an agent before the fix, with the link "https://machines.example/ai-safety/who-slows.html" pinned as a person's post
    And the agent's first save laid its posts under that pinned link, so the link is the first post and the preview fails
    When the agent reads the thread
    Then the thread document's link is "https://machines.example/articles/who-slows/" with the announcement's tags
    When the agent saves its posts again with the old link "https://machines.example/ai-safety/who-slows.html" in the last post
    Then the agent's command is refused saying "not the Story's canonical link https://machines.example/articles/who-slows/"
    When the agent reads the thread
    And the agent replaces every post with a lead, the cover, a figure and the link last, and saves it as "Claude"
    Then the save succeeded and the new version is recorded as "ellie via cli (Claude)"
    And the saved thread's first post is the agent's lead and only its last post carries the link
    When the agent previews the thread
    Then the preview passes with every check of the whole thread passed

  Scenario: save-thread refuses an agent's thread that breaks the rules, naming every problem, and saves nothing
    Given a published 4-star Article "who-slows" in the section "ai-safety" that the site serves at "/articles/who-slows/", with a cover and three figures in light and dark
    When an AI agent types "papyrus announcements threads create who-slows --agent Claude" for the person
    And the agent reads the thread
    And the agent saves a thread whose lead carries the link, whose figure has no alt text and is used twice, and whose last post has no link
    Then the agent's command is refused saying "Post 1 has a link; only the last post carries the Story's link"
    And the refusal also says "has no alt text"
    And the refusal also says "is used once"
    And the refusal also says "The last post must carry the Story's link once"
    And the thread is still at version 1
