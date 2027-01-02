@backend @topic-analysis
Feature: An editor's own session starts a topic analysis and places pending References
  The editor and admin sign-in roles may only read under `topics/` in the site's storage bucket. `topics model` and `topics context` record a run, its sample and a placement, so on a
  signed-in session (`papyrus login`) the write goes through the site's data API: the `topicsWrite` door checks who is asking and what the object is for, and answers with an address
  that accepts that one object. The editor's role gains nothing; the hosted tools write with the tools function's own role and never need the door. Nothing here touches AWS: the bucket is in memory.

  Scenario: A signed-in editor records a run through the site and nothing is written with the editor's own credentials
    Given a signed-in command line with a site that signs upload addresses
    When the editor starts an analysis of a Section for a quarter
    Then the run is recorded as pending with its saved sample
    And the editor's own credentials wrote no object under "topics/"

  Scenario: The same request is not recorded twice
    Given a signed-in command line with a site that signs upload addresses
    When the editor starts an analysis of a Section for a quarter
    And the editor starts the same analysis again
    Then the second answer is the stored run and the site signed no second address

  Scenario: A recorded run is never overwritten from a session
    Given a signed-in command line with a site that signs upload addresses
    And a finished run
    When the editor asks the site for an address to write that run's request again
    Then the site refuses and says the run is finished

  Scenario: A session cannot write an analysis
    Given a signed-in command line with a site that signs upload addresses
    And a finished run
    When the editor asks the site for an address to write that run's analysis
    Then the site refuses and says a session writes only a request and a placement

  Scenario: Pending References are placed into a finished run from the editor's session
    Given a signed-in command line with a site that signs upload addresses
    And a finished run
    When the editor asks the site for an address to write that run's placement
    Then the site signs an address for exactly that one object

  Scenario: A placement for a run that is not finished is refused
    Given a signed-in command line with a site that signs upload addresses
    And a pending run
    When the editor asks the site for an address to write that run's placement
    Then the site refuses and says the run is not finished
