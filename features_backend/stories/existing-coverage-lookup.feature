@backend @stories @coverage
Feature: Check what the newsroom already covers before pitching a lead
  Before a pitch is committed, an agent asks what the newsroom has already published or is drafting about the lead. `papyrus stories coverage` (one read operation, the
  command line and the hosted tools alike) answers with a short ranked list of published Stories and active drafts, each with its link, what it covers and the evidence for
  it: the keywords it shares, the References both rest on, and the topic cluster the lead falls in. Every source is reported checked or NOT CHECKED with its error, and a source
  that could not run is never read as "no prior coverage". It checks one lead against the whole archive and is not the recent-Reference trend scan.

  Scenario: A lead about Stuff's system and an updated police release surfaces the Vibe Journalism Story before the pitch
    Given a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks
    And an unrelated published Story about vegetable gardens
    When an agent checks coverage for the lead "Stuff, the New Zealand publisher, built a system that treated an updated police release as a fresh story, the failure the Reuters Institute described for AI newsrooms such as the one in Tucson"
    Then the first listed Story is the published "Vibe Journalism" with its dek and a link
    And its evidence names the keywords it shares and the Reuters Institute Reference both rest on
    And the draft about automated news desks is listed and marked as a draft
    And the Story about vegetable gardens is not listed
    And the topic clusters were NOT CHECKED because no cluster context is stored, and nothing was embedded

  Scenario: A Reference in the corpus is placed into a topic cluster and brings older Stories of other wording
    Given a newsroom with a stored cluster context in which a cluster holds "Vibe Journalism" and an older Story "Robots at the metro desk" that shares no word with the lead
    And a Reference "Reuters Institute report" in the corpus with a stored summary vector inside that cluster
    When an agent checks coverage for the Reference "reuters-report"
    Then the topic clusters were checked and the Reference was placed inside the cluster
    And "Robots at the metro desk" is listed with the topic cluster as its only evidence

  Scenario: A free-text lead is embedded like a summary vector and placed into the topic clusters
    Given a newsroom with a stored cluster context in which a cluster holds "Vibe Journalism" and an older Story "Robots at the metro desk" that shares no word with the lead
    And the lead's embedding is made by the site's embedding model
    When an agent checks coverage for the lead "Algorithms drafting overnight bulletins for a regional broadcaster"
    Then the lead was embedded once with the summary vectors' model and its text
    And the topic clusters were checked and the lead's text was placed inside the cluster
    And "Robots at the metro desk" is listed with the topic cluster as its only evidence
    And the topic source reports the embedding's model, tokens and cost

  Scenario: A lead that cannot be embedded leaves the topic clusters NOT CHECKED with the reason
    Given a newsroom with a stored cluster context in which a cluster holds "Vibe Journalism" and an older Story "Robots at the metro desk" that shares no word with the lead
    And the lead's embedding fails with "No OpenAI key is available here to embed the lead"
    When an agent checks coverage for the lead "Algorithms drafting overnight bulletins for a regional broadcaster"
    Then the topic clusters were NOT CHECKED and the error says "No OpenAI key is available here to embed the lead"
    And "Robots at the metro desk" is left out of the list

  Scenario: A lead embedded with another model than the clusters were made with is not placed
    Given a newsroom with a stored cluster context in which a cluster holds "Vibe Journalism" and an older Story "Robots at the metro desk" that shares no word with the lead
    And the lead's embedding is made by a model with a different dimension
    When an agent checks coverage for the lead "Algorithms drafting overnight bulletins for a regional broadcaster"
    Then the topic clusters were NOT CHECKED and the error says "not made with the same embedding model"

  Scenario: Nothing is embedded, and nothing billed, when no cluster context is stored
    Given a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks
    And the lead's embedding is made by the site's embedding model
    When an agent checks coverage for the lead "Algorithms drafting overnight bulletins for a regional broadcaster"
    Then the lead was not embedded
    And the topic clusters were NOT CHECKED and the error names papyrus topics context

  Scenario: An address already in the corpus is the lead
    Given a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks
    When an agent checks coverage for the address of the Reference "Reuters Institute report"
    Then the first listed Story is the published "Vibe Journalism" with its dek and a link

  Scenario: An address that is not in the corpus is refused and the answer says to give the text instead
    Given a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks
    When an agent checks coverage for the address "https://example.org/never-seen"
    Then the check is refused as not found and says to give the page's text as the lead instead

  Scenario: A source that cannot run is NOT CHECKED and never reads as no prior coverage
    Given a newsroom whose search document is not built
    When an agent checks coverage for the lead "Stuff treated an updated police release as a fresh story"
    Then the keyword source is NOT CHECKED with the search-document error
    And the summary says NOT CHECKED and tells the agent not to record no prior coverage
    And no source claims to have found nothing

  Scenario: No stored cluster context is a NOT CHECKED topic source, named with the command that makes it
    Given a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks
    And a Reference "Reuters Institute report" in the corpus with a stored summary vector inside that cluster
    When an agent checks coverage for the Reference "reuters-report"
    Then the topic clusters were NOT CHECKED and the error names papyrus topics context

  Scenario: Exactly one lead is required
    Given a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks
    When an agent checks coverage with no lead
    Then the check is refused as an invalid argument asking for exactly one lead

  Scenario: The command line prints the hits and each source's state
    Given a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks
    When an editor runs "papyrus stories coverage" with the Stuff lead on the command line
    Then the printed lines list the hit with its evidence and a NOT CHECKED source line for the topic clusters

  Scenario: A reader is refused
    Given a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks
    When a reader checks coverage for the lead "police release"
    Then the check is refused, saying finding Stories is for editors and admins
