Feature: An X thread is a list of posts that a person or an agent reads, edits, previews and schedules
  A thread Delivery records its posts as structured data: each post's words, its kind (lead, illustration, summary or link) and the picture it carries (the source, the dark source, the alt text
  and the caption). The words of a version are derived from the posts, and each save is one new version of the whole thread, so the lock, the edit window, the approval and the version history
  are the ones of any Delivery. `papyrus announcements threads show` prints the thread as a YAML document with the Article's illustrations to pick from, and `save-thread` saves the document back:
  posts can be added, removed and reordered, and pictures attached, replaced or removed. A save that breaks a rule is refused in plain words, every problem at once, and nothing is saved.
  The preview shows each post numbered N/M with its weight, picture and checks, then the checks of the whole thread and what it would cost. A person, or an agent acting for the signed-in person, schedules a Delivery
  for a time, and is told which other posts of the account are closer than its post spacing. Nothing here reaches X.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles and Posts rated 5 stars, with announcements On
    And a person wrote a thread with a text-only summary after the first picture before the Article was published
    And a 5-star Article with three illustrations is published

  Scenario: A hand-written thread is recorded as posts and its words are derived from them
    Then version 1 of the X Delivery records these posts
      | kind         | picture            |
      | lead         | assets/a/one.png   |
      | summary      |                    |
      | summary      |                    |
      | illustration | assets/a/two.png   |
      | illustration | assets/a/three.png |
      | link         |                    |
    And the words of version 1 are the posts' words joined by a line holding only ---

  Scenario: show-thread prints the posts and the illustrations to pick from as a YAML document
    When a person asks to show the thread of the X Delivery
    Then the shown thread is a YAML document of 6 posts and the Article's 3 illustrations to pick from
    And the last post of the document carries the Article's link and the document says so
    And the fourth post of the document has the picture "assets/a/two.png" with its dark version "assets/a/two.dark.png" and the alt text "Two boxes joined by an arrow"

  Scenario: Posts are removed in one save, which is one new version of the whole thread
    When a person saves the thread without its text-only summary post
    Then the X Delivery is at version 2 and its posts are
      | kind         | picture            |
      | lead         | assets/a/one.png   |
      | summary      |                    |
      | illustration | assets/a/two.png   |
      | illustration | assets/a/three.png |
      | link         |                    |
    And version 1 of the X Delivery still has its 6 posts

  Scenario: A post is added before the link
    When a person saves the thread with an added text-only point before the link
    Then the X Delivery is at version 2 and its posts are
      | kind         | picture            |
      | lead         | assets/a/one.png   |
      | summary      |                    |
      | summary      |                    |
      | illustration | assets/a/two.png   |
      | illustration | assets/a/three.png |
      | summary      |                    |
      | link         |                    |

  Scenario: Posts are reordered and each keeps its picture
    When a person saves the thread with its two illustration posts in the other order
    Then the X Delivery is at version 2 and its posts are
      | kind         | picture            |
      | lead         | assets/a/one.png   |
      | summary      |                    |
      | summary      |                    |
      | illustration | assets/a/three.png |
      | illustration | assets/a/two.png   |
      | link         |                    |

  Scenario: A picture is swapped between the lead and another post and keeps its dark version
    When a person swaps the picture of the lead with the picture of the first illustration post
    Then the X Delivery is at version 2 and its posts are
      | kind         | picture            |
      | lead         | assets/a/two.png   |
      | summary      |                    |
      | summary      |                    |
      | illustration | assets/a/one.png   |
      | illustration | assets/a/three.png |
      | link         |                    |
    And the dark version of the picture on the lead is "assets/a/two.dark.png"

  Scenario: A picture is replaced by another of the Article's illustrations
    When a person replaces the picture of the first illustration post with the Article's third illustration
    Then the X Delivery is at version 2 and its posts are
      | kind         | picture            |
      | lead         | assets/a/one.png   |
      | summary      |                    |
      | summary      |                    |
      | illustration | assets/a/three.png |
      | illustration |                    |
      | link         |                    |

  Scenario: A picture is removed from a post
    When a person removes the picture of the last illustration post
    Then the X Delivery is at version 2 and its posts are
      | kind         | picture            |
      | lead         | assets/a/one.png   |
      | summary      |                    |
      | summary      |                    |
      | illustration | assets/a/two.png   |
      | illustration |                    |
      | link         |                    |

  Scenario Outline: A thread that breaks a rule is refused in words and nothing is saved
    When a person tries to save the thread with <change>
    Then the thread save is refused saying "<words>"
    And nothing was saved: the X Delivery is still at its version 1 with 1 versions in its log

    Examples:
      | change                                                  | words                                                              |
      | a link in the second post                               | Post 2 has a link; only the last post carries the Story's link     |
      | no link in the last post                                | must carry the Story's link once; it has 0                         |
      | a picture that is not one of the Article's illustrations | is not one of the Story's published illustrations                  |
      | a picture with no alt text                              | has no alt text                                                    |
      | the same picture on two posts                           | a picture is used once                                             |
      | a post longer than X allows                             | Post 3 is too long for X by                                        |
      | only one post                                           | A thread has at least two posts                                    |

  Scenario: A thread whose lead has no picture is refused in words and nothing is saved
    When a person tries to save the thread with a lead that has no picture
    Then the thread save is refused saying "The lead post has no picture, and only the last post carries the Story's link, so the lead would go out as bare text; give it one of the Story's illustrations (add a picture to the Story first when it has none)"
    And nothing was saved: the X Delivery is still at its version 1 with 1 versions in its log

  Scenario: A thread saved earlier is not handed to X when its lead has no picture
    Given the thread was saved before the rule with its lead stripped of its picture
    When the deliver side sends the X Delivery
    Then the X Delivery reads "Blocked: link or share image could not be verified: the lead post has no picture and the Story's link is in the last post, so the lead would go out as bare text. Give the lead post one of the Story's illustrations (threads save-revision), or add a picture to the Story first. Nothing was sent."
    And nothing was handed to the X channel

  Scenario: show-thread, an edit and save-thread make a new version that is what goes out
    When a person edits the shown document: the lead is reworded and the alt text of the second picture is made plainer
    Then the save is a new version and showing the thread again prints the edited document
    When the deliver side sends the X Delivery
    Then the event handed to the X channel holds the edited lead and the edited alt text

  Scenario: A late save after the lock is refused as locked
    Given the X Delivery is locked at its version 1
    When a person tries to save the thread with an added text-only point before the link
    Then the thread save is refused as "locked"

  Scenario: An agent's save never changes what a person wrote: every post of a hand-written thread is pinned
    When an AI agent saves the thread with a reworded lead
    Then the agent's save changes nothing and the person's lead stays

  Scenario: An agent's save over a version a person has since replaced is refused as stale, so the agent reads again, and the person's version stays
    When an AI agent saves the thread over a version a person has since replaced
    Then the agent's save is refused as stale and the person's version stays

  Scenario: The preview numbers the posts and shows the weights, pictures, checks and the estimated cost
    When a person previews the X Delivery
    Then the preview numbers the posts 1/6, 2/6, 3/6, 4/6, 5/6, 6/6
    And each post shows its weight against 280, its picture with the alt text, and its checks
    And the whole thread's checks count, link, duplicates and alt text all pass
    And the preview estimates the whole thread at 0.290 dollars
    And the text of the command line preview numbers each post and ends with the estimated cost

  Scenario: The preview says when the media-upload price is missing
    Given the site has no media-upload price
    When a person previews the X Delivery
    Then the preview says the thread cannot be priced because the mediaUpload price is missing

  Scenario: The preview of words not yet saved names what each post and the whole get wrong
    When a person previews the words of a thread whose second post is over X's limit and whose third post has a link
    Then the preview does not pass and names the long post and the early link

  Scenario: The console previews a thread it is still editing, with its new post and moved picture, and saves nothing
    When a person previews a thread with a new empty post and the posts reordered
    Then the preview numbers the new thread's posts one to the end and names the post with no words
    And the preview keeps each picture on the post it was moved with
    And the Delivery is still at the version it was

  Scenario: The versions listing says that a Delivery is a thread and when it goes out
    When a person lists the versions of the X Delivery
    Then the listing says the Delivery is a thread, with its release time and its state

  Scenario: A person schedules a Delivery for a time with its offset
    Given the X Delivery's lock comes 5 minutes before its release
    When a person schedules the X Delivery for "2026-12-14T09:00:00-05:00"
    Then the X Delivery's release time is 2026-12-14T14:00:00Z
    And the X Delivery's lock time is 2026-12-14T13:55:00Z
    And the answer reports no spacing conflict

  Scenario: A local time is read in the zone the person names
    When a person schedules the X Delivery for "2026-12-14 09:00" in the zone "America/New_York"
    Then the X Delivery's release time is 2026-12-14T14:00:00Z

  Scenario: A local time with no zone is refused rather than read as some zone
    Given the X Delivery's release time is noted
    When a person schedules the X Delivery for "2026-12-14 09:00"
    Then the schedule is refused as "invalid_input" saying "add an offset"
    And the X Delivery's release time did not change

  Scenario: An agent schedules for the person it acts for and it is recorded as their agent
    When an AI agent schedules the X Delivery for "2026-12-14T14:00:00Z" on behalf of a person
    Then the X Delivery's release time is 2026-12-14T14:00:00Z
    And the schedule was made by the person via their agent

  Scenario: An agent with no person behind it may not schedule
    Given the X Delivery's release time is noted
    When an AI agent with no signed-in person schedules the X Delivery for "2026-12-14T14:00:00Z"
    Then the schedule is refused as "not_authorized" saying "signed-in person"
    And the X Delivery's release time did not change

  Scenario: A time that has passed is refused
    Given the X Delivery's release time is noted
    When a person schedules the X Delivery for "2026-11-12T09:00:00Z"
    Then the schedule is refused as "constraint_conflict" saying "in the past"
    And the X Delivery's release time did not change

  Scenario: A Delivery that has gone is not scheduled again
    Given the X Delivery has gone
    And the X Delivery's release time is noted
    When a person schedules the X Delivery for "2026-12-14T14:00:00Z"
    Then the schedule is refused as "constraint_conflict" saying "has gone"
    And the X Delivery's release time did not change

  Scenario: A post of the account closer than its spacing is reported in words and the move is still made
    Given the account asks for 60 minutes between posts
    And another post of the account is due at 2026-12-15T14:30:00Z
    When a person schedules the X Delivery for "2026-12-15T14:00:00Z"
    Then the X Delivery's release time is 2026-12-15T14:00:00Z
    And the answer reports one post within the spacing, in words naming that Delivery and its distance

  Scenario: A post far enough away is no conflict
    Given the account asks for 60 minutes between posts
    And another post of the account is due at 2026-12-15T14:30:00Z
    When a person schedules the X Delivery for "2026-12-15T17:00:00Z"
    Then the answer reports no spacing conflict
