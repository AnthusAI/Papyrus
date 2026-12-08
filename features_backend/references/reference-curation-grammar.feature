Feature: References on the papyrus grammar
  An editor or an agent curates References with one set of commands: add a source by its address, read its captured text, approve, reject or rate it,
  put it in a section and tag it with a Concept. Each write is conditional on the version-id and revision the Reference was read at, so a stale
  decision is refused instead of overwriting a newer one. The commands work the same on the command line and over the hosted tools.

  Scenario: A Reference added by hand is approved at once and never waits in the queue
    Given an editor signed in to a site where nobody has added "https://example.org/report"
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source for the budget story"
    Then the Reference is created and approved
    And the answer says the source is manual
    And the site was asked to accept it and nothing else

  Scenario: Adding an address that is already pending approves it
    Given an editor signed in to a site where "https://example.org/report" is already a pending Reference
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source for the budget story"
    Then no new Reference is created and the pending one is approved

  Scenario: Adding an address a person rejected leaves it rejected and says so
    Given an editor signed in to a site where a person rejected "https://example.org/report"
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source for the budget story"
    Then the Reference stays rejected
    And the answer says to use references approve to reverse that

  Scenario: A rating given with the address is recorded after the approval
    Given an editor signed in to a site where nobody has added "https://example.org/report"
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source" with a rating of 4
    Then the site was asked to accept it and then to rate it 4 stars

  Scenario: Captured text is read in slices with the next offset
    Given an editor signed in to a site where a Reference has 9 characters of captured text
    When the editor reads 3 characters of its text from offset 3
    Then the slice starts at offset 3 and says the next offset is 6
    And the command line prints the text after the lines that say where it came from

  Scenario: A section change with a stale revision is refused
    Given an editor signed in to a site where an accepted Reference changed after the editor read it
    When the editor puts it in the section "security" with the revision they read
    Then the change is refused as a stale revision and nothing is written

  Scenario: A Concept tag is added once and removed with unlink
    Given an editor signed in to a site with an accepted Concept "topic--city-council"
    When the editor tags a Reference with it twice
    Then the first answer says the tag was written and the second says it already exists
    When the editor removes the tag with a note
    Then the site is asked to reject that tag with the note
    And removing it again says there was no tag

  Scenario: A rejection carries its reason code
    Given an editor signed in to a site where nobody has added "https://example.org/report"
    When the editor rejects a Reference with the note "Off topic" and the reason code "out_of_scope"
    Then the site records the reason code "out_of_scope"
    And an unknown reason code is refused

  Scenario: A rating can be cleared and only on the revision that was read
    Given an editor signed in to a site where an accepted Reference has three stars
    When the editor clears its rating with a stale revision
    Then the change is refused as a stale revision and the rating stays
    When the editor clears its rating with the revision they read
    Then the Reference has no rating and is still accepted

  Scenario: The old references commands point to the new words
    When a person runs the old command "references text ref-1"
    Then the command line says it is now "references read-text"
    When a person runs the old command "references set-stars ref-1"
    Then the command line says it is now "references set-rating"
    When a person runs the old command "references concept-search city"
    Then the command line says it is now "knowledge concepts search"
