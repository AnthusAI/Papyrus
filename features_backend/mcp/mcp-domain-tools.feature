Feature: Site tools act with the authority of the person behind them
  Editors, readers and their agents use the papyrus tools and the reader tools with the authority of the person behind them and no more. A
  reader cannot reach a staff tool or grant itself staff authority through a tool's arguments, and one tenant cannot read
  another's records. Each card names the version it shows, so a decision, a rating or a review answer made from an out-of-date
  card is refused and cannot overwrite a newer one.

  Scenario: An editor reads the current Story and its evidence
    Given an editor connected to a site with a Story and evidence
    When the editor asks for the Story and its evidence
    Then the tools return the current Story version and the evidence lineage

  Scenario: A site without conditional writes refuses a Reference decision
    Given an editor connected to a site with a Story and evidence
    When the editor decides a Reference without a conditional-write adapter
    Then the decision is refused without changing the Reference

  Scenario: A reader cannot use staff tools
    Given a reader connected to a site with a verified site subject
    When the reader asks for the Story
    Then the staff tool is refused

  Scenario: A reader submission uses the verified site subject
    Given a reader connected to a site with a verified site subject
    When the reader submits a link
    Then the site's reader policy receives the verified site subject

  Scenario: A Reference card identifies its current version and revision
    Given an editor connected to a site with a current Reference
    When the editor opens the Reference by its lineage
    Then the Reference card identifies the current version and revision

  Scenario: A tenant cannot read a Reference without an ownership key
    Given an editor connected to a shared site with a current Reference
    When the editor opens the Reference by its lineage
    Then the Reference read is refused

  Scenario: An agent accepts the Reference shown on a current card
    Given an editor connected to a site with a current Reference
    When the agent accepts the Reference shown on the card
    Then the site receives the current version and revision for an agent decision

  Scenario: An agent decides a Reference on a backend that serves one publication under a tenant
    Given an editor connected to a tenant-scoped site that declares one publication with a current Reference
    When the agent accepts the Reference shown on the card
    Then the site receives the current version and revision for an agent decision

  Scenario: A tenant-scoped backend that does not declare one publication refuses a Reference decision
    Given an editor connected to a shared site with a current Reference
    When the agent accepts the Reference shown on the card
    Then the Reference decision is refused

  Scenario: A Reference read gives an agent everything the write tools need
    Given an editor connected to a tenant-scoped site that declares one publication with a current Reference
    When the editor searches References for the title in another letter case
    Then the Reference hit carries its version, revision, rating, curation status, source address and prediction
    And a Reference stamped for another publication is not in the results

  Scenario: A Reference search returns a page and a continuation token while more remain
    Given an editor connected to a tenant-scoped site that declares one publication with three matching References
    When the editor searches References with a page size of two
    Then the result holds two References and a continuation token

  Scenario: A Reference stamped for another publication is never decided
    Given an editor connected to a tenant-scoped site that declares one publication with a Reference stamped for another tenant
    When the agent accepts the Reference shown on the card
    Then the Reference decision is refused

  Scenario: A tenant-scoped backend that declares one publication offers every command whose rows it owns
    Given a staff identity connected to the private site-tools service of a tenant-scoped site that declares one publication
    When the editor lists the site's tools
    Then the Reference, assignment, review, evidence, Concept, knowledge and Story link commands are offered and the help of each group lists them

  Scenario: A tenant-scoped backend without the declaration offers no Reference command
    Given a staff identity connected to the private site-tools service of a tenant-scoped site without the declaration
    When the editor lists the site's tools
    Then no Reference command is offered
    And no assignment, review, evidence, Concept, knowledge or Story link command is offered, and the help and guides stop naming them

  Scenario: An editor reads an Assignment on a backend that declares one publication
    Given an editor connected to a tenant-scoped site that declares one publication with an Assignment for its own Story
    When the editor opens that Assignment
    Then the Assignment is shown

  Scenario: An agent rates the Reference shown on a current card
    Given an editor connected to a site with a current Reference
    When the agent rates the Reference shown on the card with four stars
    Then the site receives the current version, revision and four stars for an agent rating

  Scenario: An outdated Reference card cannot be rated
    Given an editor connected to a site with a current Reference
    When the agent rates an outdated Reference card
    Then the Reference rating is refused

  Scenario: A Reference stamped for another publication is never rated
    Given an editor connected to a tenant-scoped site that declares one publication with a Reference stamped for another tenant
    When the agent rates the Reference shown on the card with four stars
    Then the Reference rating is refused

  Scenario: A tenant-scoped backend that does not declare one publication refuses a Reference rating
    Given an editor connected to a shared site with a current Reference
    When the agent rates the Reference shown on the card with four stars
    Then the Reference rating is refused

  Scenario: An outdated Reference card cannot be accepted
    Given an editor connected to a site with a current Reference
    When the agent accepts an outdated Reference card
    Then the Reference decision is refused

  Scenario: A reader cannot give itself staff authority through tool arguments
    Given a reader connected to the private site-tools service
    When the reader includes an administrative role in a tool request
    Then the service refuses the forged role

  Scenario: Reader tools are unavailable when the site has no reader plugin
    Given a reader connected to the private site-tools service without a reader plugin
    When the reader lists the site's tools
    Then the reader sees no reader tools

  Scenario: A tenant cannot read another publication's assignment
    Given an editor connected to a shared site with an Assignment for another publication
    When the editor opens that Assignment
    Then the Assignment read is refused

  Scenario: A Story search returns the matching Stories, best first, with a continuation token while more remain
    Given an editor connected to a site with a searchable Story
    When the editor searches for the Story with a page size of two
    Then the result contains the Story and a continuation token

  Scenario: A Story search finds a match however old it is, in one page
    Given an editor connected to a site whose only match is in the oldest of many Stories
    When the editor searches for a word in any letter case
    Then the result holds the match and no continuation token

  Scenario: A Story search leaves out spiked and retired Stories unless asked
    Given an editor connected to a site with a published, a spiked and a retired Story that match
    When the editor searches for the Stories
    Then only the published Story is listed
    When the editor searches for the Stories including archived ones
    Then all three Stories are listed

  Scenario: A Story card carries its editorial metadata and links
    Given an editor connected to a site with a published Story that has front matter and a linked Reference and Concept
    When the editor opens the Story
    Then the card shows the slug, address, subtitle, blurb, authors, publication time, front matter, Reference and Concept

  Scenario: A Story's versions are listed without their text and one version's text is read on demand
    Given an editor connected to a site with a Story saved in two versions
    When the editor lists the Story's versions
    Then no version carries its text
    When the editor reads the first version
    Then that version's text is returned

  Scenario: The next-step answer is brief, offers only what the tools can do and sees the Story's rating
    Given an editor connected to a site with a published Story that has a star rating
    When the editor asks for the next Story procedure steps
    Then the answer names no command line or local file outside its hints
    And the answer is short and shows the Story as rated

  Scenario: A tool refusal says what was wrong
    Given an editor connected to a site with a Story saved in two versions
    When the editor asks for a Story that does not exist
    Then the refusal is not_found and names the Story
    When the editor searches with a page size of five hundred
    Then the refusal is invalid_argument and names the limit field
    When the site-tools service is asked for a Story that does not exist
    Then the service answers not_found without any internal detail

  Scenario: An agent answers an open review with its own attribution
    Given an editor connected to a site with an open review
    When the agent answers the current review with feedback
    Then the saved answer names the agent and returns the updated revision

  Scenario: A review changed after it was opened
    Given an editor connected to a site with an open review
    When the agent answers an outdated review
    Then the review answer is refused as stale

  Scenario: An agent in an editor's session answers a publish approval request as the editor may
    Given an editor connected to a site with a publish approval request
    When the agent tries to approve the publish request
    Then the request is answered

  Scenario: A concurrent review answer wins the storage race
    Given an editor connected to a site with an open review
    And another answer wins before the agent's update
    When the agent answers the current review with feedback
    Then the review answer is refused as stale

  Scenario: An editor agent rates the Story shown on a current card
    Given an editor connected to a site with a rateable Story
    When the agent gives that Story four stars
    Then the Story card shows four stars and a new revision

  Scenario: A changed Story rating rejects an outdated card
    Given an editor connected to a site with a rateable Story
    When the agent rates the Story from an outdated card
    Then the Story rating is refused as stale

  Scenario: A reader cannot rate a Story through a staff tool
    Given a reader connected to a site with a verified site subject
    When the reader tries to rate a Story
    Then the staff tool is refused

  Scenario: A saved draft remains saved when its editorial check is unavailable
    Given an editor connected to a site with the agent draft operation
    When the agent saves a new draft and its check is unavailable
    Then the tool reports both the saved draft and the check status

  Scenario: A Story procedure does not mistake inaccessible assignments for missing work
    Given an editor connected to a site with a rateable Story
    When the editor asks for the next Story procedure steps
    Then the direction and research steps are reported as unknown

  Scenario: A publish request returns the person's approval state
    Given an editor connected to a site with a publish request operation
    When the agent requests publication for the current Story
    Then the tool reports a pending human approval request

  Scenario: A Story search with no match returns an empty result cleanly
    Given an editor connected to a site with a searchable Story
    When the editor searches for a phrase no Story contains
    Then the result holds no Stories and no continuation token

  Scenario: A Story search pages through every match, and no page is empty
    Given an editor connected to a site of many Stories whose oldest two match
    When the editor searches for a phrase that only the oldest Stories contain with a page size of one until it is done
    Then the oldest Stories are found

  Scenario: A Story search hides translations unless a language is asked for
    Given an editor connected to a site with an original Story and a Spanish and a Chinese translation of it
    When the editor searches for the Story
    Then only the original is listed
    When the editor searches for the Story in the language "es-419"
    Then only the Spanish translation is listed and its summary names the language
    When the editor searches for the Story in the language "all"
    Then all three Stories are listed

