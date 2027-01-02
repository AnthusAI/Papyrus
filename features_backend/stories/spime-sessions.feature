Feature: Papyrus records who operated the client
  A person or agent identifies their session once, including when reading the newsroom.
  Editors can follow a subsequent change to its source without turning reads into story history.

  Scenario: An agent discovers setup before identifying itself
    Given an agent has opened a Papyrus connection without a declaration
    When it requests provenance setup help and then a newsroom read
    Then setup is available and the undeclared read reaches no newsroom operation

  Scenario: An agent uses one CLI declaration for two newsroom reads
    Given an interactive agent has configured its model identity in the shell
    When it requests today's overview twice with the CLI
    Then both requests read the newsroom without writing history or borrowing human authority
