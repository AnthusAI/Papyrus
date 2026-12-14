@checklist-gate
Feature: A Story cites in one syntax, and a Gatsby component is converted to it
  A Papyrus body cites a source with a [@key] marker where it stands, the source's CSL-JSON in the front matter citations under that key, and
  ::citations{format="apa"} where the bibliography goes. The MDX components of the earlier Gatsby site, <Citation data={{ ... }} /> and <CitationsList />, are not a body
  syntax: they print as plain text and leave the References section empty. A save or a publish refuses a body that holds one, naming each, and
  papyrus stories citations convert STORY hoists them (the data is read as a plain object literal, never run). It is a dry run that prints the diffs unless it is
  given --apply, which saves the next version of the Story. Nothing is converted unless every component can be read.

  Background:
    Given a Story at the "copywriting" stage
    And the current version is number 3 and the outline marker is on version 2

  Scenario: A dry run shows the diffs and saves nothing
    Given the draft body is
      """
      Zechner built it small.<Citation data={{ type: "webpage", title: "A minimal agent", author: [{ family: "Zechner", given: "Mario" }], URL: "https://example.org/zechner", issued: { 'date-parts': [[2025, 11, 30]] } }} /> That is the claim.

      <CitationsList citationFormat="apa" />
      """
    When the editor converts the Story's citations
    Then the conversion answers a dry run with 1 citation and 1 list
    And the body diff shows "[@zechner2025]" and "::citations{format=\"apa\"}"
    And the front matter diff shows "zechner2025:"
    And the Story is still at version 3

  Scenario: Applying saves the next version in the one syntax
    Given the draft body is
      """
      Zechner built it small.<Citation data={{ type: "webpage", title: "A minimal agent", author: [{ family: "Zechner", given: "Mario" }], URL: "https://example.org/zechner", issued: { 'date-parts': [[2025, 11, 30]] } }} /> That is the claim.

      <CitationsList citationFormat="apa" />
      """
    When the editor converts the Story's citations with --apply
    Then the Story is at version 4
    And the current body has no Citation or CitationsList component
    And the current body holds the marker "[@zechner2025]" and the line "::citations{format=\"apa\"}"
    And the current front matter cites "zechner2025" at "https://example.org/zechner"
    And converting the Story's citations again finds nothing to convert

  Scenario: Citations that touch become one marker, one address is one key and a second work of a year takes a letter
    Given the draft body is
      """
      Both agree.<Citation data={{ title: "One", author: "Ann Smith", URL: "https://example.org/1", issued: { 'date-parts': [[2025]] } }} /><Citation data={{ title: "Two", author: "Bo Smith", URL: "https://example.org/2", issued: { 'date-parts': [[2025]] } }} /> Later the first again.<Citation data={{ title: "One", URL: "https://example.org/1" }} />
      """
    When the editor converts the Story's citations with --apply
    Then the current body holds the marker "[@smith2025; @smith2025b]"
    And the current body holds the marker "[@smith2025]"
    And the current front matter cites "smith2025b" at "https://example.org/2"

  Scenario: A component that cannot be read stops the conversion and names it
    Given the draft body is
      """
      A claim.<Citation data={{ title: oops }} /> Another.<Citation data={{ title: "Fine", URL: "https://example.org/fine" }} />
      """
    When the editor converts the Story's citations with --apply
    Then the conversion is refused with "Nothing was converted"
    And the Story is still at version 3

  Scenario: A save or a publish refuses a body with a component and says what to write
    Given the draft body is
      """
      A claim.<Citation data={{ title: "Pi vs OMP", URL: "https://example.org/pi" }} />

      <CitationsList />
      """
    When the body is checked for saving
    Then the check refuses it with a message naming the "<Citation> on line 1 (Pi vs OMP)"
    And the refusal also names the "<CitationsList> on line 3"
    And the refusal says to write a "[@key]" marker and "::citations{format=\"apa\"}"

  Scenario: A component shown as code is not refused
    Given the draft body is
      """
      Write it as `<Citation data={{}} />` or in a fence:

      ```
      <Citation data={{ title: "x" }} />
      ```
      """
    When the body is checked for saving
    Then the check accepts the body

  Scenario: The one syntax renders an inline author-date credit and an APA References list
    Given the draft body is
      """
      Zechner built it small.[@zechner2025] Two authors agree.[@lee2024]

      ::citations{format="apa"}
      """
    And the front matter cites "zechner2025" as "Mario Zechner" in 2025 at "https://example.org/zechner"
    And the front matter cites "lee2024" as the authors "Ann Lee" and "Bo Park" in 2024 at "https://example.org/lee"
    When the body is rendered on a site whose citations inline style is "author-date"
    Then the page reads "(Zechner, 2025)" linked to "https://example.org/zechner"
    And the page reads "(Lee & Park, 2024)" linked to "https://example.org/lee"
    And the References list has 2 entries in APA style, the first starting with "Zechner, M. (2025)"

  Scenario: A site that declares nothing keeps the numbered markers
    Given the draft body is
      """
      Zechner built it small.[@zechner2025]

      ::citations{format="apa"}
      """
    And the front matter cites "zechner2025" as "Mario Zechner" in 2025 at "https://example.org/zechner"
    When the body is rendered on a site whose citations setting is not declared
    Then the page holds the bracketed number 1 linking to "#citation-1"
