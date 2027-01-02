Feature: A Story with pictures is saved through the site
  An editor or an agent revises an illustrated Story from the hosted tools or the command line. The new version keeps every picture its text and front matter still name, pointing at the same stored files, and is written in one step with the version itself: a save that cannot keep a picture writes nothing.

  Background:
    Given a Story whose current version has a cover "assets/budget/cover.png" with dark twin "assets/budget/cover.dark.png" and an inline figure
    And I am signed in as an editor of the site

  Scenario: A text change from the hosted tools keeps every picture
    When I run "stories save-revision" on the hosted tools with a changed body that still names the three pictures
    Then a new version exists
    And the new version has a MediaAsset row for each of the three pictures pointing at the same stored files
    And the Story publishes without an image-missing refusal

  Scenario: The command line gives the same result
    When I run "papyrus stories save-revision" with the same body
    Then the answer equals the hosted answer apart from ids and times

  Scenario: A new slug on an illustrated Story
    When I run "stories update" with a new slug
    Then the new version has the slug and the same three pictures

  Scenario: A picture dropped from the text is not carried
    When I save a body that no longer names the inline figure
    Then the new version has rows for the cover and its dark twin only

  Scenario: A picture that is not stored is refused before anything is written
    When I save a body that names "assets/budget/missing.png"
    Then the save is refused and the message names "assets/budget/missing.png"
    And no new version and no MediaAsset row exists

  Scenario: A stale save writes nothing
    Given another save has made a newer version
    When I save with the version id I read earlier
    Then the Story save is refused as stale
    And no MediaAsset row was written for my version

  Scenario: An agent's save is recorded as the agent's
    When an agent saves through the hosted tools with its provenance
    Then the version's actor and provenance are what a save of a Story without pictures records
