@backend @concept-tags
Feature: An editor rebuilds the concept pages after tagging, without AWS rights
  A concept's wiki page reads its related coverage from the site's knowledge snapshot, and only a new snapshot shows a new tag. Writing the
  snapshot into the site store took the operator's AWS rights (`papyrus knowledge snapshot --site-bucket`), so an editor who tagged Stories
  with a concept could not make its page list them. `papyrus knowledge snapshot --newsroom` asks the newsroom's content-actions function to do
  it with the function's own rights: it builds the snapshot from the stored records, writes the files that changed, and re-renders each
  published concept page whose entity file changed. A site whose weekly knowledge run builds topic beats leaves the snapshot to that run.

  Background:
    Given an accepted editor concept "Comprehension gap" with the hashtag "cognitive-debt"
    And an accepted editor concept "Reality collapse" with the hashtag "reality-collapse"
    And a published story "gap" titled "The comprehension gap" at "/articles/the-comprehension-gap/"
    And a published story "harari" titled "Harari on understanding" at "/articles/harari-on-understanding/"
    And the story "gap" is tagged with "Comprehension gap" by a signed-in editor
    And the story "harari" is tagged with "Reality collapse" by a signed-in editor
    And the site has published concept pages for "cognitive-debt" and "reality-collapse"

  Scenario: Rebuilding writes the snapshot and re-renders the concept pages it changed
    When the newsroom rebuilds the site's knowledge snapshot
    Then the site store has an entity file "cognitive-debt" whose related coverage lists "The comprehension gap"
    And the concept pages re-rendered are "cognitive-debt" and "reality-collapse"
    And the rebuild reports success

  Scenario: Only the pages of concepts whose coverage changed are re-rendered
    Given the newsroom rebuilt the site's knowledge snapshot
    And a published story "proofs" titled "Proofs nobody can check" at "/articles/proofs/"
    And the story "proofs" is tagged with "Comprehension gap" by a signed-in editor
    When the newsroom rebuilds the site's knowledge snapshot
    Then the concept pages re-rendered are "cognitive-debt"
    And the site store has an entity file "cognitive-debt" whose related coverage lists "Proofs nobody can check"

  Scenario: A rebuild with nothing new re-renders no page
    Given the newsroom rebuilt the site's knowledge snapshot
    When the newsroom rebuilds the site's knowledge snapshot
    Then no concept page was re-rendered

  Scenario: A site whose weekly run builds topic beats is left to that run
    Given the site's stored snapshot has 2 topic beats
    When the newsroom tries to rebuild the site's knowledge snapshot
    Then the rebuild is refused because the weekly knowledge run builds the beats
    And no snapshot file was written

  Scenario: The editor's request is scheduled as a task with a job record the command can follow
    When a signed-in editor asks the newsroom for a knowledge snapshot rebuild
    Then the newsroom answers that the rebuild is scheduled with the job key "knowledge#snapshot"
    And a "knowledge-snapshot" task was scheduled in the content-actions function
