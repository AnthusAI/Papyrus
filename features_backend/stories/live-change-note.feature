Feature: A site can require a note on every change to a live Story
  Readers of a published Story are owed a word when its facts change. Each site has a live change note setting, kept beside its publish approval
  setting: optional (the default) or required. Where it is required, a new version of a live Story publishes only with a public correction, or with
  the declaration that no fact changed. The rule is the same for a person and for an agent, and the published version records which of the two was given.
  A first publish changes nothing a reader has seen, so it never needs a note.

  Background:
    Given a published article titled "Machines read the fine print" on a site with no publish gate setting
    And a new version of it titled "Machines skim the fine print"

  Scenario: Where the note is optional a new version of a live Story publishes without one
    When an agent publishes the new version
    Then the live page reads "Machines skim the fine print"
    And the published version records no statement about the change

  Scenario: Where the note is required a new version without one is refused and nothing public changes
    Given the site requires a note on every change to a live Story
    When an agent publishes the new version
    Then the publish is refused with code "live-change-note-required"
    And the live page still reads "Machines read the fine print"
    And the refusal names the public correction and the declaration that no fact changed

  Scenario: Declaring that no fact changed publishes the new version and is recorded
    Given the site requires a note on every change to a live Story
    When an agent publishes the new version declaring that no fact changed
    Then the live page reads "Machines skim the fine print"
    And the published version says no fact changed, and only the editors' record names "Example assistant"

  Scenario: A person is held to the same rule
    Given the site requires a note on every change to a live Story
    When an editor publishes the new version
    Then the publish is refused with code "live-change-note-required"
    And the live page still reads "Machines read the fine print"

  Scenario: A first publish needs no note
    Given the site requires a note on every change to a live Story
    And a draft article that was never published
    When an agent publishes the draft that was never published
    Then the draft that was never published is live

  Scenario: Setting the note leaves the site's publish approval as it was
    Given the site's publish approval is required
    And the site requires a note on every change to a live Story
    Then the site's publish approval is still required
