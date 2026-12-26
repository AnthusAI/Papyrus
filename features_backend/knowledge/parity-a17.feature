Feature: The graph artifact reads and the classifier example export run on the caller's own sign-in from both surfaces
  Listing the imported graph artifacts, checking the entity graph and exporting the decisions people made as classifier examples need no AWS login. Each runs the function it
  always ran on the caller's own client, from the command line and from the papyrus tool, and the two answers are the same.

  Scenario: The command line and the tool list the same graph artifacts
    Given an A17 site with one imported graph artifact and one decided link suggestion
    When the A17 list graph artifacts verb runs from the command line and from the tool
    Then both A17 answers name the same one graph artifact

  Scenario: The tool takes the corpus as an ID and needs no steering file
    Given an A17 site with one imported graph artifact and one decided link suggestion
    When an A17 editor asks the tool to list graph artifacts for the corpus "corpus-news"
    Then the A17 site was asked for the graph artifacts of "corpus-news"

  Scenario: The tool answers the exported examples in the output file argument
    Given an A17 site with one imported graph artifact and one decided link suggestion
    When an A17 editor asks the tool to export the link examples for the corpus "corpus-news"
    Then the A17 answer holds one example line

  Scenario: An agent's call is recorded under the person it works for
    Given an A17 site with one imported graph artifact and one decided link suggestion
    When an agent working for a person runs the A17 check entity graph verb
    Then the A17 audit record names the person and the agent

  Scenario: The six verbs that cannot run on the caller's token stay command-line only
    Then the A17 ledger holds exactly the six verbs that were not moved
