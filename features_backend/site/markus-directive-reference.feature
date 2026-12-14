Feature: Every directive the renderer accepts is described in the Markus directive reference
  An author or an agent writing a Story body or a page needs one place that says which blocks exist, what attributes each takes and what a save
  refuses. The reference in docs/markus-content-markup.md has one section for each directive, and the guide "markus-directives" served on the
  command line and over MCP names them all. The directives are read from the code, never from a list kept by hand: Markus's registry as Papyrus
  registers it, the Papyrus content markup that is lowered before Markus runs, and the page blocks of authored pages. A directive added to the
  renderer without a section fails here, and so does a section that leaves out one of its attributes.

  Scenario: The reference describes every directive the renderer accepts
    When the Markus directive reference is compared with the directives the renderer accepts
    Then the reference has a section for every directive and no section for one that does not exist
    And every section names each of its attributes and allowed values

  Scenario: The first example of each Markus block is accepted by the registry
    When the Markus directive reference is compared with the directives the renderer accepts
    Then the first example under each Markus block is accepted by Papyrus's registry

  Scenario: The agent guide names every directive
    When the Markus directive reference is compared with the directives the renderer accepts
    Then the guide "markus-directives" names every directive

  Scenario: A directive added to the renderer without a section is reported
    Given a reference that describes only the callout block
    When the Markus directive reference is compared with the directives the renderer accepts
    Then the comparison reports that "::image" has no section

  Scenario: A section that leaves out an attribute is reported
    Given a reference whose callout section never names "kind"
    When the Markus directive reference is compared with the directives the renderer accepts
    Then the comparison reports "the section for :::callout does not name `kind`"

  Scenario: A section for a directive that does not exist is reported
    Given a reference with a section for "::tweetx"
    When the Markus directive reference is compared with the directives the renderer accepts
    Then the comparison reports "the Directive reference has a section for ::tweetx, which the renderer does not accept"

  Scenario: A page block is refused when a Story is saved
    When I derive the body of an article using the directive "band"
    Then the derivation fails with code "markus-validation"
    And no body IR is produced
