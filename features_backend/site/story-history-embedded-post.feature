Feature: An article whose earlier version embedded an X post still publishes
  The public history of a Story draws its earlier versions. An embedded X post (`::tweet`) that an editor later took out is still in those versions, and
  the history shows it as the post's address: the saved copy of the post is private front matter and never reaches the history. Machines on Machines,
  2026-12-22: the history could not draw the post, so the whole page build failed and the published article kept showing its old draft page.

  Scenario: The history of a Story whose earlier version embedded a post
    Given a Story history entry whose earlier version embeds the X post "https://x.com/example/status/1234567890123456789" and whose later version does not
    When the public history entry is drawn
    Then its Before side links to "https://x.com/example/status/1234567890123456789"
    And its After side does not name the post
