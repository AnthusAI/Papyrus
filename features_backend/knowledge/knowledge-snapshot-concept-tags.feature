@backend @concept-tags
Feature: A story or Reference tagged with a concept appears on that concept's page
  An editor or an agent tags a story with a concept by one `tagged_with` edge (`related_to` in rows written before the rename), through
  `papyrus stories concepts link` or the newsroom. The concept's wiki page lists its related coverage, its trend and its neighbours from the
  knowledge snapshot, and the snapshot counts only items linked to an entity. A tag is a person's (or a newsroom procedure's) confirmed
  decision, so the snapshot counts a current tag exactly as it counts a confirmed mention the extractor found. Before this, an editor's
  concept whose stories were tagged but never mentioned by the extractor had no entity file at all, and its page showed an empty
  "Related coverage" section. The related coverage of a story is its title and the address of its page, which the site's projector places,
  so only a published story the projector places appears there; a draft never does, and a projector that places no page for any
  published story (the site's static directory missing) is refused instead of building entities with empty coverage.

  Background:
    Given an accepted editor concept "Comprehension gap" with the hashtag "cognitive-debt"
    And a published story "gap" titled "The comprehension gap" at "/articles/the-comprehension-gap/"
    And a draft story "wip" titled "Notes toward a comprehension gap piece"

  Scenario: A story tagged with a concept is the concept's related coverage
    Given the story "gap" is tagged with "Comprehension gap" by a signed-in editor
    When the knowledge snapshot is built from the stored tags
    Then the snapshot has an entity file "cognitive-debt" with 1 item
    And its related coverage lists "The comprehension gap" at "/articles/the-comprehension-gap/"

  Scenario: A draft tagged with a concept is not its related coverage
    Given the story "gap" is tagged with "Comprehension gap" by a signed-in editor
    And the story "wip" is tagged with "Comprehension gap" by a signed-in editor
    When the knowledge snapshot is built from the stored tags
    Then the snapshot has an entity file "cognitive-debt" with 1 item
    And its related coverage lists "The comprehension gap" at "/articles/the-comprehension-gap/"
    And its related coverage does not list "Notes toward a comprehension gap piece"

  Scenario: A site whose projector places no pages is refused
    Given the site's projector places no page for any published story
    When the published stories are loaded for the snapshot
    Then the load is refused with a message about the site's static directory

  Scenario: A tag stored under the older name counts the same way
    Given the story "gap" is tagged with "Comprehension gap" under the older name "related_to"
    When the knowledge snapshot is built from the stored tags
    Then the snapshot has an entity file "cognitive-debt" with 1 item

  Scenario: A Reference tagged with a concept counts too
    Given a Reference document "storey" titled "Storey on triple debt" is tagged with "Comprehension gap" by a signed-in editor
    When the knowledge snapshot is built from the stored tags
    Then the snapshot has an entity file "cognitive-debt" with 1 item
    And its related coverage lists "Storey on triple debt" at "https://example.org/storey"

  Scenario: A tag a person rejected does not count
    Given the story "gap" has a tag for "Comprehension gap" that a person rejected
    When the knowledge snapshot is built from the stored tags
    Then the snapshot has no entity file "cognitive-debt"

  Scenario: An untagged concept still has no entity file
    When the knowledge snapshot is built from the stored tags
    Then the snapshot has no entity file "cognitive-debt"
