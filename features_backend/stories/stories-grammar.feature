Feature: The stories group on the unified grammar
  An editor or an agent reads, writes, checks, links, schedules and publishes a Story with one set of commands, on the command line and over MCP.
  Every write quotes the version-id and revision it read. Who is acting, and whether a publish counts as approved, is decided on the site from the sign-in client.

  Scenario: An agent reads a Story's full metadata and schedule with show
    Given an editor reads a Story on a site that schedules
    When the editor reads "stories show story-1" through papyrus
    Then the answer carries the card, the signals and the schedule
    And an operator also gets the newsroom rows

  Scenario: Update saves a new version and refuses a stale revision
    Given a Story in a site's records
    When the editor updates its title and dek
    Then a new version is saved with the merged front matter
    And updating again with the old revision is refused as stale

  Scenario: Move-stage refuses the stages that have their own commands
    Given a Story in a site's records
    When the editor moves it to the stages published, spiked and retired
    Then each is refused and names its own command

  Scenario: The next-step hints name only commands the grammar accepts
    Given a Story in a site's records
    When the editor asks for next-steps
    Then every hinted command parses in the grammar

  Scenario: Complete-step accepts only the site's step names
    Given an editor reads a Story on a site that schedules
    When the editor completes a step called "nonsense"
    Then it is refused and lists the Story's steps

  Scenario: A long refusal of complete-step is shown whole
    Given an editor reads a Story on a site whose checklist refuses the review step with a long explanation
    When the editor completes a step called "review_people"
    Then the refusal is shown whole, not cut short

  Scenario: Localize requests a translation of the published version
    Given a published Story on a site that translates into Spanish
    When the editor asks for a translation into "es-419"
    Then the request for the published text is written

  Scenario: The newsroom's Translate action asks for the translation as the signed-in person
    Given a published Story on a site that translates into Spanish
    When a person in the newsroom asks for a translation into "es-419"
    Then the request for the published text is written for that person

  Scenario: A translation a person asks for is published when the run saves it, because the site publishes clean translations
    Given a published Story on a site that translates into Spanish
    When the editor asks for a translation into "es-419"
    Then the request asks for the clean translation to be published

  Scenario: The newsroom's Translate action is refused for a language the site does not translate into
    Given a published Story on a site that translates into Spanish
    When a person in the newsroom asks for a translation into "fr"
    Then it is refused as a language the site does not translate into and nothing is written

  Scenario: List-localizations shows every enabled language
    Given a published Story on a site that translates into Spanish
    When the editor lists the localizations
    Then there is a row for "es-419" that is not up to date

  Scenario: Link and unlink a Reference
    Given a Story in a site's records
    And a current link from the Story to a Reference
    When the editor unlinks the Reference twice
    Then the link is taken back once and the second time nothing changes

  Scenario: Schedule-publish pins a version, show reports it, and cancel-schedule removes it
    Given an editor reads a Story on a site that schedules
    When the editor schedules the version and then cancels the schedule
    Then the site was asked to schedule that version and then to clear it

  Scenario: A publish from the CLI, an agent or the newsroom carries the signed-in person's approval
    Given a Story in a site's records
    When the CLI, an agent and the newsroom each publish it
    Then every publish carries who approved it, and the newsroom's carries the person

  Scenario: Unpublish needs the published version and a reason
    Given a published Story on a site that translates into Spanish
    When the editor unpublishes with the wrong version and then the right one
    Then the first is refused as stale and the second takes the page down

  Scenario: Spike refuses a published Story
    Given a published Story on a site that translates into Spanish
    When the editor spikes it
    Then it is refused and names the unpublish command

  Scenario: Retire refuses a Story that was never published
    Given a Story in a site's records
    When the editor retires a Story that was never published
    Then the retirement is refused and nothing changes

  Scenario: The read tool refuses delete and names the write tool
    Given an editor reads a Story on a site that schedules
    When the editor reads "stories delete story-1 --version-id v --revision r --reason x" through papyrus
    Then the answer names papyrus_write

  Scenario: Rating from the CLI records the person and the agent label
    Given an editor reads a Story on a site that schedules
    When the editor rates it 4 stars with the agent label "Claude"
    Then the site is asked to rate it with that label and the revision the editor read

  Scenario: A Story that was only created can be read, updated and moved
    Given a Story that was created and never saved
    When the editor reads it, moves it to the next stage and then retitles it
    Then each answers with the version it quoted instead of a stale version
    And the retitle is the Story's second version and the first is superseded

  Scenario: Creating, saving and moving a Story name the next step and keep its checklist current
    Given a Story that was created and never saved
    When the editor moves it to the next stage and then saves a new version from files
    Then the creation, the move and the save each answer with the next step as commands the grammar accepts
    And the checklist was brought up to date by the move and by the save
    And the text output of each prints the next step

  Scenario: Create can open a reporting assignment with the Story
    Given an editor reads a Story on a site that schedules
    When the editor creates a Story with an assignment
    Then the Story is created without the flag being sent to the site and the reporting assignment names it

  Scenario: A failed assignment keeps the Story and says how to retry
    Given an editor reads a Story on a site that schedules
    When the editor creates a Story with an assignment that cannot be opened
    Then the Story is created and the answer says the assignment was not created and how to retry
    And the text output says so

  Scenario: Create and update refuse a type the site does not offer
    Given a checkout of a site that offers the types "article" and "post"
    When the editor creates a Story of type "essay" and updates a Story to type "essay"
    Then both are refused naming the types the site offers and nothing is sent to the site

  Scenario: Listing Stories takes any type the site offers
    Given a checkout of a site that offers the types "release" and "article"
    When the editor lists the Stories of the type "release"
    Then the list is not refused for its type

  Scenario: Listing and searching refuse a type the site does not offer
    Given a checkout of a site that offers the types "release" and "article"
    When the editor lists Stories of type "essay" and searches Stories of type "essay"
    Then both are refused naming the types the site offers and nothing is sent to the site
