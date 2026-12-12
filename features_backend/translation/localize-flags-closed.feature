Feature: The flag review requests of held translations are closed, because no translation is held any more
  An older release held a translation when a check found an error and raised a flag review request for a person, one for each run, so a Story that was
  translated again and again had several open at once. Nobody in-house can answer a flag about Spanish or Chinese, and the translator agent now revises a
  translation until it declares it done, so no flag has a purpose. Saving a translation closes every open flag an older release raised on its lineage (one for
  each version the lineage ever saved, found through the lineage's own versions, never a list of every open request). A lineage that is never translated again is
  covered by a migration the deploy runs once per site, like the other post-deploy migrations: it reads the open requests of the review state index once,
  keeps the ones the translation procedure raised, and withdraws each as superseded, so its state and its reason are recorded. A clean run leaves a marker in the
  site store, and a later deploy reads the marker and nothing else. A request nobody in the translation procedure raised is never touched.

  Background:
    Given a site whose store has no migration marker
    And an older release held translations and left these flag review requests open: three on "story-a--es-419", one on "story-b--zh-Hans" and one on "story-c--es-419"
    And a budget flag and a flag raised by someone else are open too

  Scenario: The deploy closes every open flag of the translation procedure, as superseded
    When the deploy runs the migration
    Then the five flags of the translation procedure are withdrawn
    And each says in its history that it was superseded because no translation is held any more
    And the budget flag and the other person's flag are still open
    And the migration reports 5 closed

  Scenario: A flag a person already answered is left as it is
    Given a person answered one of the flags on "story-a--es-419" with "acknowledge"
    When the deploy runs the migration
    Then that flag is still answered and 4 flags are withdrawn

  Scenario: The migration runs once per site
    When the deploy runs the migration
    And a flag is raised afterwards and the deploy runs again
    Then the second deploy reads the marker, closes nothing and reports "already closed"
    And the later flag is still open

  Scenario: A dry run names the flags and closes none
    When the migration is previewed
    Then it names 5 flags and none is withdrawn
