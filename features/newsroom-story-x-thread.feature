@brand-agnostic
Feature: The Story editor has an "X announcement" step where the thread is written before the Story publishes
  A multi-post X thread is a person's work. Once the article is saved, the editor writes the thread on the same Story, with the thread editor the Announcements page opens: the posts, a
  picture for each from the article's illustrations with its alt text, the final post with the Story's link, and the time it goes out. It is stored with the Story as its X Delivery, a
  draft, and goes out when the Story publishes, whatever the Story's rating. A Story has one X announcement: a thread replaces an automatic single post that has not gone, and is
  refused in words when a post already went. These scenarios run in the demo workspace, which holds seeded Stories, names no real account or address and sends nothing: X stays off.

  Scenario: A Story with no X announcement offers to write the thread
    Given I open the Story with no X announcement in the editor at 1440 by 1000
    Then the X announcement step should say "There is no X announcement for this Story yet"
    And the X announcement step should offer "Write the X thread"

  Scenario: The editor writes the thread before publication, in the thread editor, and sets when it goes out
    Given I open the Story with no X announcement in the editor at 1440 by 1000
    When I write the X thread
    Then the X announcement step should say "goes out when the Story publishes"
    And the thread editor should show 1 post cards
    And post 1 should be the "Link post"
    When I add a post after post 1
    And I replace the words of post 1 with "Slow water is on shelves."
    And I save a new version
    Then the draft editor should say "Saved as version 2"
    And the thread editor should show 2 post cards
    When I pick a send time 30 hours from now and set it
    Then the send time message should say it goes out

  Scenario: A Story that is not saved yet has no X announcement step
    Given I open a new Story in the editor at 1440 by 1000
    Then there should be no X announcement step
