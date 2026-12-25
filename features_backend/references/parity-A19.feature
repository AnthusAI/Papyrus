Feature: A catalog's sources are filed as pending References on the caller's own sign-in from both surfaces
  Filing a catalog needs no AWS login. The function runs on the caller's own client, files a capped slice with a continue token, and the three verbs that start
  subprocesses or need a local steering file stay command-line only.

  Scenario: An editor files the sources of a small catalog through the tool
    Given an A19 site and a catalog of 3 sources
    When the A19 editor files the catalog through the tool
    Then the A19 site holds 3 intake requests and the answer reports 3 created

  Scenario: A large catalog is filed in capped slices
    Given an A19 site and a catalog of 25 sources
    When the A19 editor files the catalog through the tool
    Then the A19 site holds 20 intake requests and the answer gives the continue token "20"

  Scenario: An editor asking for more than the cap in one call is refused
    Given an A19 site and a catalog of 25 sources
    When the A19 editor asks for 25 sources in one call
    Then the A19 call is refused with a plain message and nothing is filed

  Scenario: An agent's call is recorded under the person it works for
    Given an A19 site and a catalog of 1 sources
    When an A19 agent working for a person files the catalog through the tool
    Then the A19 audit record names the person and the agent

  Scenario: The three verbs that cannot run on the caller's token stay in the ledger
    Then the A19 ledger holds exactly the three verbs that were not moved
