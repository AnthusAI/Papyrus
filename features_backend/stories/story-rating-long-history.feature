@backend
Feature: A rating is judged against the Story's true current version however long its history is
  The store ends a page of versions at a size limit, so a Story with long bodies spans several pages well before it reaches the row limit.
  The rating writes read every page, so a Story with many versions accepts a rating that names its current version, and still refuses one that names a stale version.
  (PPY-6af9d5 fixed the same fault for reads; this covers the rating writes.)

  Scenario: A Story of 30 versions across several pages accepts a rating with the current revision
    Given a Story of 30 versions whose history is read in pages of 7
    When an agent rates it with the current version and revision
    Then the rating is stored

  Scenario: A genuinely stale version or revision is still refused
    Given a Story of 30 versions whose history is read in pages of 7
    When an agent rates it with an older version or an older revision
    Then the rating is refused as stale_revision and nothing is stored

  Scenario: The newsroom rating finds the current version across pages
    Given a Story of 30 versions whose history is read in pages of 7
    When an editor rates an early version of it
    Then the rating lands on the current version
