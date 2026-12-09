Feature: An Article is announced on X as an illustrated thread, and a Post keeps its one post
  A site can ask for its Articles to be announced on X as a thread: a lead that gives the idea and carries no link, one post for each distinct published illustration with its alt text and the
  one point it helps explain, text-only section summaries only where they advance the story, and one last post with the Article's canonical link. A picture shown in a light and a dark
  version is one illustration. It is the same Announcement and the same X Delivery as a single post, not a second pipeline: the site's rules, review policy, edit window, approval, pause,
  budget, post spacing, dry run and link check all apply to it. The setting is off for every site until its owner turns it on, and a Post is never a thread. The whole ordered thread and its
  estimated cost are shown before anything goes out. Caducus makes the posts: Papyrus hands it the whole thread once, with the verified pictures and the posts already confirmed, a retry
  after a confirmed prefix continues after it, and an ambiguous answer from X stops the thread until a person has read the account. Nothing here reaches X: the channel is a stand-in that
  behaves as the proposed Caducus contract says.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release

  Scenario: A site that never turned threads on announces an Article as one post
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    Then the announcement settings say Articles are not announced as threads
    When a 5-star Article with three illustrations is published
    Then the X Delivery is one post with no thread plan
    And nothing was handed to the X channel

  Scenario: A Post keeps its one announcement when threads are on
    Given the site announces Articles and Posts rated 5 stars as threads, in Dry run
    When a 5-star Post is published
    Then the X Delivery is one post with no thread plan
    And the announcement settings say Articles are announced as threads

  Scenario: An Article with three illustrations is a thread, shown whole with its cost, in a dry run
    Given the site announces Articles and Posts rated 5 stars as threads, in Dry run
    And the model drafts a thread with a text-only summary after the first picture
    When a 5-star Article with three illustrations is published
    Then the X Delivery reads "Dry run: not sent"
    And the thread has these posts in order
      | kind         | picture              | alt text                       |
      | lead         |                      |                                |
      | illustration | assets/a/one.png     | A box with a secret inside     |
      | summary      |                      |                                |
      | illustration | assets/a/two.png     | Two boxes joined by an arrow   |
      | illustration | assets/a/three.png   | Three layers                   |
      | link         |                      |                                |
    And the three pictures are distinct although the first and the second also have dark versions
    And the lead has no link and the thread has exactly one link, the Article's tagged utm_source=x, utm_medium=social and utm_campaign=announcement, in its last post
    And every post of the thread weighs no more than 280
    And the Delivery lists the checks structure, length, markup, media, cost and facts as passed
    And the preview of the X Delivery shows 6 posts and an estimated total cost of 0.290
    And nothing was handed to the X channel
    And nothing was spent

  Scenario: A thread that drops a picture is a draft whose checks failed, and it asks once
    Given the site announces Articles and Posts rated 5 stars as threads, in Dry run
    And the model drafts a thread that leaves out the last picture
    When a 5-star Article with three illustrations is published
    Then the X Delivery reads "Blocked: check failed"
    And the Announcement's flag says "The thread leaves out illustration 2"

  Scenario: A picture with no alt text fails the draft
    Given the site announces Articles and Posts rated 5 stars as threads, in Dry run
    When a 5-star Article whose last picture has no alt text is published
    Then the X Delivery reads "Blocked: check failed"
    And the Announcement's flag says "has no alt text"

  Scenario: Threads cannot be turned on without a checked upload price
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    When the owner turns threads on without a media-upload price
    Then the settings are refused saying "Set a checked media-upload price"
    And the announcement settings say Articles are not announced as threads

  Scenario: Threads cannot be turned on with announcements On until the installed Caducus can post one
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    And Caducus cannot post a thread yet
    When the owner turns threads on and announcements On
    Then the settings are refused saying "cannot post a thread yet"
    And the announcement settings say Articles are not announced as threads

  Scenario: A person's machine without Caducus checks threads by what the backend's Caducus can do
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    And the backend's Caducus can post a thread but this machine has no Caducus
    When a person checks turning threads and announcements On
    Then the check passes with Articles announced as threads and announcements On
    And the announcement settings say Articles are not announced as threads

  Scenario: Saving settings from a machine without Caducus is decided by the backend's Caducus too
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    And the backend's Caducus can post a thread but this machine has no Caducus
    When the owner turns threads on and announcements On
    Then the announcement settings say Articles are announced as threads

  Scenario: A Caducus on the person's machine does not make up for one the backend lacks
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    And the backend's Caducus cannot post a thread but this machine has one
    When a person checks turning threads and announcements On
    Then the settings are refused saying "cannot post a thread yet"

  Scenario: A backend that does not say what its Caducus can do is not taken to support threads
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    And the backend's X status does not report what its Caducus can do
    When a person checks turning threads and announcements On
    Then the settings are refused saying "cannot post a thread yet"

  Scenario: The X status reports what the Caducus in the function that serves it can do, and 0.7.0 posts threads
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    And the function that serves the X status carries Caducus 0.7.0
    When the X status is served
    Then the X status reports that Articles can be announced as threads: yes
    When a person checks turning threads and announcements On
    Then the check passes with Articles announced as threads and announcements On

  Scenario: A sender without thread support is reported as not supporting them
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    And the function that serves the X status carries a Caducus that cannot post a thread
    When the X status is served
    Then the X status reports that Articles can be announced as threads: no
    When a person checks turning threads and announcements On
    Then the settings are refused saying "cannot post a thread yet"

  Scenario: A function that serves the X status without Caducus does not guess that threads work
    Given the site announces Articles and Posts rated 5 stars, in Dry run
    And the function that serves the X status carries no Caducus
    When the X status is served
    Then the X status reports that Articles can be announced as threads: no
    When a person checks turning threads and announcements On
    Then the settings are refused saying "cannot post a thread yet"

  Scenario: On hands Caducus the whole thread once, with the pictures checked at the handoff
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    When a 5-star Article with three illustrations is published
    And the deliver side sends the X Delivery
    Then exactly one event was handed to the X channel under the Delivery's first attempt id
    And that event holds the thread's 6 posts in order, the last carrying the Article's link
    And the event describes three pictures, each with the bytes' SHA-256 and the alt text, and no post is made yet

  Scenario: Caducus posts the thread in order and the Delivery reads Sent
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    And a 5-star Article with three illustrations is published
    And the deliver side sends the X Delivery
    When Caducus posts it for $0.31
    And the deliver side reads what Caducus recorded
    Then the X Delivery reads "Sent"
    And Caducus made 6 posts, each a reply to the one before it
    And the X Delivery's attempt records the 6 posts confirmed

  Scenario: A retry after a confirmed prefix continues after it and posts nothing twice
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    And a 5-star Article with three illustrations is published
    And the deliver side sends the X Delivery
    And X will accept only 3 posts of it
    And Caducus posts it for $0.31
    And the deliver side reads what Caducus recorded
    And the X Delivery reads "Failed"
    And the X Delivery's attempt records the 3 posts confirmed
    When a person retries the X Delivery
    And the deliver side sends the X Delivery
    And X accepts the rest
    And Caducus posts it for $0.31
    And the deliver side reads what Caducus recorded
    Then the X Delivery reads "Sent"
    And the second event was handed the 3 confirmed posts to continue after
    And Caducus made 6 posts in all, none of them twice

  Scenario: An ambiguous answer from X stops the thread and asks for reconciliation instead of reposting
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    And a 5-star Article with three illustrations is published
    And the deliver side sends the X Delivery
    And X gives no clear answer after 2 posts of it
    And Caducus posts it for $0.31
    When the deliver side reads what Caducus recorded
    Then the X Delivery reads "Blocked: thread outcome ambiguous: reconcile it against the account at X"
    And a review request about the Delivery says "reconcile it against the account at X"
    And the X Delivery's attempt records the 2 posts confirmed
    And the deliver side does not send it again
    When a person reads the account and reconciles the 3 posts that are there
    And the deliver side sends the X Delivery
    And X accepts the rest
    And Caducus posts it for $0.31
    And the deliver side reads what Caducus recorded
    Then the X Delivery reads "Sent"
    And Caducus made 6 posts in all, none of them twice

  Scenario: A thread the budget cannot finish is not begun
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    And the budget is $0.25 for the cycle
    And a 5-star Article with three illustrations is published
    When the deliver side sends the X Delivery
    Then the X Delivery reads "Blocked: budget reached"
    And nothing was handed to the X channel
    And announcements are paused for the budget

  Scenario: Words that make a different number of posts are refused when saved, so no picture is left without its post
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    And a 5-star Article with three illustrations is published
    And a person removes the second post from the Delivery's words
    Then the words were refused saying "is a thread of 6 posts and these words make 5"
    When the deliver side sends the X Delivery
    Then exactly one event was handed to the X channel under the Delivery's first attempt id
    And that event holds the thread's 6 posts in order, the last carrying the Article's link

  Scenario: A thread drafted before posts were recorded still sends, from its words and its recorded plan
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    And a 5-star Article with three illustrations is published
    And the X Delivery is an older thread, drafted before its posts were recorded
    When the deliver side sends the X Delivery
    Then exactly one event was handed to the X channel under the Delivery's first attempt id
    And that event holds the thread's 6 posts in order, the last carrying the Article's link
    And the event describes three pictures, each with the bytes' SHA-256 and the alt text, and no post is made yet

  Scenario: The words of an older thread that no longer match its recorded plan are never sent
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    And a 5-star Article with three illustrations is published
    And the X Delivery is an older thread, drafted before its posts were recorded
    And a person removes the second post from the Delivery's words
    When the deliver side sends the X Delivery
    Then the X Delivery reads, starting with "Blocked: The words of"
    And nothing was handed to the X channel

  Scenario: A site whose Caducus cannot post a thread sends nothing and says so
    Given the site announces Articles and Posts rated 5 stars as threads, with announcements On
    And the model drafts a thread with a text-only summary after the first picture
    And a 5-star Article with three illustrations is published
    And Caducus cannot post a thread yet
    When the deliver side sends the X Delivery
    Then the X Delivery reads "Blocked: thread: the installed Caducus release cannot post a thread, so nothing was sent"
    And nothing was handed to the X channel
