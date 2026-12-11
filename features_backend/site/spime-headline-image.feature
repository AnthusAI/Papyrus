Feature: A headline picture change shows both pictures in the story history
  A reader opening "Headline image updated" in a Story's history sees the headline picture as it was before the change and as it is after it. When one side
  had no headline picture, that side says so instead of showing nothing. It holds however the picture was put on the Story: with the sign-in-only picture
  tools (images apply through the site's image function) or saved with its file from the command line.

  The history reads a version's pictures only from that version's own tenant's MediaAsset rows, and checks the stored bytes against the digest the row
  records. A new version takes its tenant from the version it follows, so its picture rows take the same tenant, even when the client that saved it had no
  tenant scope of its own. Machines on Machines, 2026-12-11: a cover saved that way had a row with no tenant, and the history showed a blank Before and
  "Historical picture unavailable." After (PPY-716252).

  Background:
    Given I am signed in as an editor of the site holding no AWS credentials
    And a Story "story-1" with no cover
    And a candidate "c-1" with a dark twin, brought in by upload and marked ours

  Scenario: The first headline picture, set with the sign-in-only picture tools
    When I run "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    And a reader opens the story history entry for that version
    Then the entry is labeled "Headline image updated"
    And the Before side says "No headline image."
    And the After side shows the cover picture of "c-1"
    And neither side says "Historical picture unavailable."

  Scenario: A replaced headline picture shows the old picture and the new one
    Given story-1 already has the cover "c-1"
    And a candidate "c-2" with a dark twin of another picture, brought in by upload and marked ours
    When I apply candidate "c-2" as the cover
    And a reader opens the story history entry for that version
    Then the entry is labeled "Headline image updated"
    And the Before side shows the cover picture of "c-1"
    And the After side shows the cover picture of "c-2"
    And neither side says "Historical picture unavailable."

  Scenario: A cover saved with its file by a command line that has no tenant scope
    Given the command line saving story-1 has no tenant scope of its own
    When it saves a version whose front matter names the cover file "cover.png" from a local folder
    Then the new version and its cover's MediaAsset row both carry the Story's tenant "ours"
    When a reader opens the story history entry for that version
    Then the entry is labeled "Headline image updated"
    And the Before side says "No headline image."
    And the After side shows the saved cover file
    And neither side says "Historical picture unavailable."
