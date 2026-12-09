Feature: References on the papyrus grammar
  An editor or an agent curates References with one set of commands: add a source by its address, read its captured text, approve, reject or rate it,
  put it in a section and tag it with a Concept. Each write is conditional on the version-id and revision the Reference was read at, so a stale
  decision is refused instead of overwriting a newer one. The commands work the same on the command line and over the hosted tools.

  Scenario: A Reference added by hand is approved at once and never waits in the queue
    Given an editor signed in to a site where nobody has added "https://example.org/report"
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source for the budget story"
    Then the Reference is created and approved
    And the answer says the source is manual
    And the site was sent one request, which carried the approval

  Scenario: Adding an address that is already pending approves it
    Given an editor signed in to a site where "https://example.org/report" is already a pending Reference
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source for the budget story"
    Then no new Reference is created and the pending one is approved

  Scenario: Adding an address a person rejected leaves it rejected and says so
    Given an editor signed in to a site where a person rejected "https://example.org/report"
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source for the budget story"
    Then the Reference stays rejected
    And the answer says to use references approve to reverse that

  Scenario: Stars given with the address travel in the request that creates the Reference
    Given an editor signed in to a site where nobody has added "https://example.org/report"
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source" with 4 stars
    Then the site was sent one request, which carried the approval and 4 stars
    And the answer's Reference is accepted and rated 4 stars

  Scenario: Stars given for an address that is already accepted are recorded with the rating call
    Given an editor signed in to a site where "https://example.org/report" is already an accepted Reference
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source" with 4 stars
    Then the site was asked to rate it 4 stars after the intake
    And the answer says the source was not approved by this add

  Scenario: A source added with stars and a section is approved, rated and filed in one command
    Given an editor signed in to a site with a section "Privacy & Security" where nobody has added "https://example.org/report"
    When the editor files the new source "https://example.org/report" titled "City budget report" because "Primary source" with 4 stars in the section "security"
    Then the site was sent one request, which carried the approval, 4 stars and the section "security"
    And the answer's Reference is in the section "Privacy & Security" rated 4 stars

  Scenario: A section the site does not have adds nothing
    Given an editor signed in to a site with a section "Privacy & Security" where nobody has added "https://example.org/report"
    When the editor files the new source "https://example.org/report" titled "City budget report" because "Primary source" in the section "nowhere"
    Then the add is refused because there is no section "nowhere" and the site was sent nothing

  Scenario: The answer returns at once and says the capture and prediction continue
    Given an editor signed in to a site where nobody has added "https://example.org/report"
    When the editor adds "https://example.org/report" titled "City budget report" because "Primary source for the budget story"
    Then the answer says the capture is none and the prediction is pending
    And the answer says the intake continues on the site and that references show prints its progress

  Scenario: Showing a Reference prints its section and how far its intake has got
    Given an editor signed in to a site where an accepted Reference is in the section "Privacy & Security" with its text captured and its prediction made
    When the editor shows the Reference
    Then the card names the section "Privacy & Security"
    And the card says the capture is full, the prediction is ready and nothing continues

  Scenario: The command line takes --stars and --section, and refuses the old --rating by name
    When the command line is given "references add https://example.org/report --title T --rationale W --stars 4 --section security"
    Then the add is sent to the site with 4 stars and the section "security"
    When the command line is given "references add https://example.org/report --title T --rationale W --rating 4"
    Then the command line is refused saying --rating is not available and --stars rates it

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
