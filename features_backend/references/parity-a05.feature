Feature: Retiring citation stubs runs on the caller's own sign-in
  The command that archives the unreviewed References a paper's bibliography created runs from the command line and from the hosted tools on the caller's own
  site sign-in, with no AWS credentials. It is for the site's admin group, and an agent names whose instruction it followed.

  Scenario: An admin retires the stubs of a corpus
    Given a site that holds two citation stubs
    When an admin person runs references retire-citation-stubs for the corpus
    Then both stubs are archived by the machine
    And no AWS call was made

  Scenario: A dry run writes nothing
    Given a site that holds two citation stubs
    When an admin person runs references retire-citation-stubs as a dry run
    Then no stub is written

  Scenario: An editor is refused
    Given a site that holds two citation stubs
    When an editor runs references retire-citation-stubs for the corpus
    Then the call is refused for the admin group and nothing is written

  Scenario: An agent without a quoted instruction is refused
    Given a site that holds two citation stubs
    When an admin's agent runs references retire-citation-stubs without an instruction
    Then the call asks for the instruction and its quote
