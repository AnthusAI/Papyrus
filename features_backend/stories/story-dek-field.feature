@backend @story-dek
Feature: The dek an editor changes is the dek the page draws
  A Story has two descriptive lines on purpose: the `dek` (the subtitle read under the headline on the article page) and the `blurb` (the standalone summary for
  cards and index pages). There is no `subtitle` field: `papyrus stories update --dek`, the console's Dek field and the MCP `story_update` all write the front
  matter key `dek`, the one the page draws. Saving a dek leaves one dek key, not an older `deck` beside it. Nothing here reaches a real site, login or AWS.

  Scenario: Updating the dek writes the field the page reads
    Given a story whose front matter has a title and an older deck
    When an editor updates its dek to "The new dek"
    Then its front matter has the dek "The new dek" and no deck or subtitle key

  Scenario: There is no subtitle option
    Given a story whose front matter has a title and an older deck
    When an editor updates its subtitle to "Nope"
    Then the update is refused and the front matter is unchanged
