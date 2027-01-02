@brand-agnostic
Feature: The newsroom's draft editor shows an X thread post by post, previews it the way X shows it, saves it as one version and schedules it
  An X Delivery that is a thread (a lead, a post for each picture, a summary and the Story's link last) opens as a list of post cards, not one box of words. An editor changes a post's
  words in place, adds a post after any card, deletes a post, moves a post up or down, and attaches, replaces or removes a picture chosen from the Story's illustrations, with its alt text
  filled in and editable. The preview looks like X: the posts stacked and numbered N/M with a reply line between them, each with its weight against 280, its picture with an ALT badge and
  its own checks, and at the top the checks of the whole thread and what posting it would cost. The preview follows the editing before anything is saved. One Save makes one version of the
  whole thread; when the thread breaks a rule the save is refused in words and each problem shows beside the post it names. A person sets when the Delivery goes out with a date and time
  picker, read in the browser's time zone; a time that crowds another post of the account is said in words, and a time that has passed is refused. A Delivery that is one post keeps the
  words editor it had. Every state is a mark and words together, never colour alone. These scenarios run in the demo workspace, which holds seeded Deliveries, names no real account or
  address and sends nothing: X stays off.

  Scenario: A thread opens as a list of post cards, not one box of words
    Given I open the X thread in the draft editor at 1440 by 1000
    Then the thread editor should show 5 post cards
    And post 1 should be a "Lead" and post 5 should be the "Link post"
    And there should be no single box of words
    And the draft editor should say it is "Version 1" drafted by "Drafted by the machine"

  Scenario: The preview looks like X, with every post numbered and its checks
    Given I open the X thread in the draft editor at 1440 by 1000
    Then the preview should number the posts 1/5, 2/5, 3/5, 4/5, 5/5
    And each post in the preview should show its weight against 280 and its three checks
    And the pictures in the preview of posts 2 and 3 should carry an ALT badge
    And a reply line should join the posts in the preview
    And the thread checks "Number of posts", "Link in the last post", "No picture twice", "Alt text on every picture" and "Writing rules" should have passed
    And the thread preview should say "Every check passed"
    And the estimated cost should say "Estimated cost: $0.270 for 5 posts and 2 picture uploads."

  Scenario: Editing a post in place updates the preview and its meter before anything is saved
    Given I open the X thread in the draft editor at 1440 by 1000
    When I replace the words of post 4 with "The archive took two years to digitise."
    Then the preview of post 4 should read "The archive took two years to digitise."
    And the meter of post 4 should read "39 of 280"
    And the editor should say there are unsaved changes that make version 2
    And the versions should list only version 1

  Scenario: A post over the X limit says by how much, on its card and in the preview
    Given I open the X thread in the draft editor at 1440 by 1000
    When I replace the words of post 4 with 300 letters
    Then the meter of post 4 should read "20 over"
    And the preview check "Length" of post 4 should show "Failed" with a mark
    And the thread preview should say "A check failed"

  Scenario: A writing rule that fails is shown with the thread's checks
    Given I open the X thread in the draft editor at 1440 by 1000
    When I replace the words of post 4 with "The archive, we believe, took two years."
    Then the thread check "Writing rules" should show "Failed" with a mark
    And the thread check "Writing rules" should say "Avoid"

  Scenario: An editor adds a post after any card and the posts renumber
    Given I open the X thread in the draft editor at 1440 by 1000
    When I add a post after post 1
    Then the thread editor should show 6 post cards
    And the new post 2 should be empty and have the cursor
    And the preview should number the posts 1/6, 2/6, 3/6, 4/6, 5/6, 6/6
    And the preview check "Words" of post 2 should show "Failed" with a mark
    And the preview check "Words" of post 2 should say "Post 2 has no words"

  Scenario: A post added after the link post goes before it, because the link post stays last
    Given I open the X thread in the draft editor at 1440 by 1000
    When I add a post after post 5
    Then the thread editor should show 6 post cards
    And post 6 should be the "Link post"
    And the move and delete controls of the link post should be disabled

  Scenario: An editor deletes a post
    Given I open the X thread in the draft editor at 1440 by 1000
    When I delete post 4
    Then the thread editor should show 4 post cards
    And the preview should number the posts 1/4, 2/4, 3/4, 4/4
    And the editor should say there are unsaved changes that make version 2

  Scenario: An editor moves a post up and down
    Given I open the X thread in the draft editor at 1440 by 1000
    When I move post 3 up
    Then the words of post 2 should read "Their lamp schedules show how the light followed the weather."
    And the picture of post 2 should be "lamp-room.svg"
    When I move post 2 down
    Then the words of post 2 should read "The keepers logged every tide by hand, on charts like this one."

  Scenario: A post cannot be moved past the link post, and the first post cannot move up
    Given I open the X thread in the draft editor at 1440 by 1000
    Then the "Move post 1 up" control should be disabled
    And the "Move post 4 down" control should be disabled

  Scenario: An editor replaces a picture, and its alt text comes with it, ready to edit
    Given I open the X thread in the draft editor at 1440 by 1000
    When I choose to replace the picture of post 2
    Then the picture chooser should offer "harbor-map.svg" and say this post has its own picture and another is on post 3
    When I choose the picture "harbor-map.svg"
    Then the picture of post 2 should be "harbor-map.svg"
    And the alt text of post 2 should read "A harbor map with the safe channel drawn as a dotted line"
    When I replace the alt text of post 2 with "The safe channel into the harbor, drawn as a dotted line"
    Then the preview alt badge of post 2 should have the title "The safe channel into the harbor, drawn as a dotted line"

  Scenario: An editor attaches a picture to a post and removes another
    Given I open the X thread in the draft editor at 1440 by 1000
    When I remove the picture of post 3
    Then post 3 should have no picture and be a "Summary"
    And the thread check "Alt text on every picture" should have passed
    When I choose to attach a picture to post 4
    And I choose the picture "lamp-room.svg"
    Then the picture of post 4 should be "lamp-room.svg"
    And the alt text of post 4 should read "The lamp room of a lighthouse at night, its beam sweeping out to sea"

  Scenario: A picture with no alt text fails the thread's alt check
    Given I open the X thread in the draft editor at 1440 by 1000
    When I replace the alt text of post 2 with ""
    Then the thread check "Alt text on every picture" should show "Failed" with a mark
    And the preview should show "No ALT" on the picture of post 2

  Scenario: One save makes one version of the whole thread
    Given I open the X thread in the draft editor at 1440 by 1000
    When I replace the words of post 4 with "The archive took two years to digitise."
    And I add a post after post 1
    And I replace the words of post 2 with "The tide is the story."
    And I move post 3 down
    And I save a new version
    Then the draft editor should say "Saved as version 2"
    And the thread editor should show 6 post cards
    And the draft editor should say it is "Version 2" drafted by "Edited by Preview editor"
    And the versions should list version 2 as the newest and version 1 as well
    And the editor should say these are the posts of version 2
    And the save button should be disabled
    And the words of post 2 should read "The tide is the story."

  Scenario: A refused save shows each problem beside the post it names
    Given I open the X thread in the draft editor at 1440 by 1000
    When I replace the words of post 2 with "The keepers logged the tide. https://elsewhere.example/page"
    And I replace the alt text of post 3 with ""
    And I save a new version
    Then the draft editor should say "Not saved"
    And post 2 should show the problem "Post 2 has a link; only the last post carries the Story's link"
    And post 3 should show the problem "has no alt text"
    And post 1 should show no problem
    And the words of post 2 should read "The keepers logged the tide. https://elsewhere.example/page"
    And the versions should list only version 1

  Scenario: A thread with too few posts is refused for the whole thread
    Given I open the X thread in the draft editor at 1440 by 1000
    When I delete post 1
    And I delete post 1
    And I delete post 1
    And I delete post 1
    And I save a new version
    Then the draft editor should say "Not saved"
    And the thread problems should say "A thread has at least two posts"
    And the versions should list only version 1

  Scenario: A save that the thread has moved past is refused in plain words and the posts stay
    Given I open the X thread in the draft editor at 1440 by 1000
    And another editor "Sierra" saves the thread as the next version
    When I replace the words of post 4 with "Mine, written while Sierra saved."
    And I save a new version
    Then the draft editor should say "Not saved. You were editing version 1, and version 2 was saved by Sierra"
    And the words of post 4 should read "Mine, written while Sierra saved."
    And the draft editor should offer to open the newest version

  Scenario: After the lock a late edit is refused in words
    Given I open the X thread in the draft editor at 1440 by 1000
    And the Delivery is locked for sending
    When I replace the words of post 4 with "A late edit."
    And I save a new version
    Then the draft editor should say "was locked"
    And the draft editor should say "explicit unlock"

  Scenario: An editor starts from an older version
    Given I open the X thread in the draft editor at 1440 by 1000
    And another editor "Sierra" saves the thread as the next version
    When I replace the words of post 4 with "Mine, written while Sierra saved."
    And I save a new version
    And I choose to open the newest version
    And I choose to use the words of version 1
    Then the words of post 1 should read "Slow water changes how a harbor feels. Tide tables turn a century of hand-kept logs into the numbers a harbor plans by."
    And the editor should say there are unsaved changes that make version 3

  Scenario: A person sets the send time and the card says when it goes out in their time zone
    Given I open the X thread in the draft editor at 1440 by 1000
    When I pick a send time 30 hours from now and set it
    Then the send time message should say it goes out
    And the send time should say it is at least 60 minutes from every other post of the account

  Scenario: A send time that crowds another post of the account is said in words, and the move is still made
    Given I open the X thread in the draft editor at 1440 by 1000
    When I pick a send time 26 hours and 20 minutes from now and set it
    Then the send time message should say it goes out
    And the send time should name the other post and say how many minutes from this one it is
    And the send time should say the account asks for 60 minutes between posts

  Scenario: A time that has passed is refused in words
    Given I open the X thread in the draft editor at 1440 by 1000
    When I pick a send time 2 hours ago and set it
    Then the send time should be refused with "is in the past"

  Scenario: A Delivery that has gone is not scheduled again
    Given I open the X thread that has been sent in the draft editor at 1440 by 1000
    Then the send time control should be disabled and say the Delivery is sent

  Scenario: A single post keeps today's words editor
    Given I open the X draft in the draft editor at 1440 by 1000
    Then there should be no thread editor
    And the words should read "Slow water is on shelves. https://machines.example/slow-water"
    And the preview should show the X weight "49 of 280"
    And there should be no send time control

  Scenario: An editor opens the thread from the Announcements list
    Given I open the announcements page at 1440 by 1000
    When I choose "Open the draft" on the line of the thread announcement
    Then the thread editor should show 5 post cards

  Scenario: The thread editor fits a phone
    Given I open the X thread in the draft editor at 390 by 800
    Then the draft editor should not scroll sideways
    And the thread editor should show 5 post cards
    And every control on the post cards should have an accessible name

  Scenario: The thread editor fits an iPad
    Given I open the X thread in the draft editor at 820 by 1100
    Then the draft editor should not scroll sideways
    And the thread editor should show 5 post cards
