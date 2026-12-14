@checklist-gate
Feature: The fact-check reads the citations a Story really makes
  A Papyrus body cites with a [@key] marker, a front matter citations entry and ::citations{format="apa"}. The MDX component of the earlier Gatsby site,
  <Citation data={{ type: "webpage", title: "...", URL: "..." }} />, is not a body syntax: a save or a publish refuses it (see story-citation-convert.feature). A version
  saved before that refusal can still hold components, so the citation check reads them the way the renderer read them (the JSX tag and its JavaScript object, not a
  pattern over the text), together with front matter [@key] markers and inline links. A component's source is keyed by a hash of its address (or by its position when
  it has none), and its passage is the text before it, the same as for a [@key] marker.

  A check must never pass while checking none of a Story's real citations. Markup that looks like a citation but that the check cannot read (a <Citation> that
  does not parse, a footnote, a reference-style link) is listed as uncovered in the worklist, and recording is refused while any is uncovered, naming each.

  The checker also tells apart a source that moved behind a sign-in page (its own finding), accepts text pasted in for a site that refuses programs and records
  it as checker-supplied with who supplied it, matches a quoted line past the differences between converters (curly and straight quotes, dashes, white space,
  no-break spaces and the ellipsis character), and shows the closest line it found, with a similarity, when a quote is not in the source.

  Background:
    Given a Story at the "copywriting" stage
    And the current version is number 3 and the outline marker is on version 2

  Scenario: Nine Citation components and one inline link all appear in the worklist
    Given the draft body is
      """
      Fact one is true.<Citation data={{ type: "webpage", title: "One", URL: "https://example.org/1" }} /> Fact two is true.<Citation data={{ type: "webpage", title: "Two", URL: "https://example.org/2" }} /> Fact three is true.<Citation data={{ type: "webpage", title: "Three", URL: "https://example.org/3" }} /> Fact four is true.<Citation data={{ type: "webpage", title: "Four", URL: "https://example.org/4" }} />

      Fact five is true.<Citation data={{ type: "webpage", title: "Five", URL: "https://example.org/5" }} /> Fact six is true.<Citation
        data={{
          type: "article-journal",
          title: "Six, with > and }} inside",
          author: [{ family: "Smith", given: "Ada" }, { literal: "The Lab" }],
          URL: "https://example.org/6", // a comment
        }}
      /> Fact seven is true.<Citation data={{ type: "webpage", title: 'Seven', URL: "https://example.org/7" }} /> Fact eight is true.<Citation data={{ type: "webpage", title: "Eight", URL: "https://example.org/8" }} />

      Fact nine is true.<Citation data={{ type: "webpage", title: "Nine", URL: "https://example.org/9" }} /> A tenth fact is in [a report](https://example.org/10).

      <CitationsList citationFormat="apa" />
      """
    When the checker asks for the worklist
    Then the worklist lists 10 sources
    And the worklist lists the source at "https://example.org/1"
    And the worklist lists the source at "https://example.org/9"
    And the worklist lists the source at "https://example.org/10"
    And the worklist source at "https://example.org/6" is titled "Six, with > and }} inside" by "Ada Smith; The Lab"
    And the worklist has 10 passages
    And the worklist passage 1 reads "Fact one is true."
    And the worklist passage 6 reads "Fact six is true."
    And the worklist lists nothing as uncovered

  Scenario: A component's source is keyed by its address, so the same source cited twice is one source with two passages
    Given the draft body is
      """
      The first claim.<Citation data={{ type: "webpage", title: "Same", URL: "https://example.org/same" }} /> The second claim.<Citation data={{ type: "webpage", title: "Same", URL: "https://example.org/same" }} />
      """
    When the checker asks for the worklist
    Then the worklist lists 1 sources
    And the worklist has 2 passages

  Scenario: A component with no address is keyed by its position
    Given the draft body is
      """
      A claim from a book.<Citation data={{ type: "book", title: "A Book", author: "Someone" }} />
      """
    When the checker asks for the worklist
    Then the worklist lists the source "component-position-1" with no address

  Scenario: A Citation in a code example is not a citation
    Given the draft body is
      """
      Write it like this:

      ```mdx
      <Citation data={{ title: "Example", URL: "https://example.org/example" }} />
      ```

      Or inline as `<Citation data={{}} />`.
      """
    When the checker asks for the worklist
    Then the worklist lists 0 sources
    And the worklist lists nothing as uncovered

  Scenario: A check of a Story cited by components records and closes the step
    Given the draft body is
      """
      Agencies shall use the new term.<Citation data={{ type: "legal-case", title: "Executive Order 14434", URL: "https://www.federalregister.gov/eo-14434" }} /> Researchers disagree with the name. [a survey](https://example.org/survey)
      """
    And the Story's checklist exists
    And the source at "https://www.federalregister.gov/eo-14434" reads "Sec. 2. Agencies shall use the term Super Intelligence in place of Artificial Intelligence."
    And the source at "https://example.org/survey" reads "Most researchers we surveyed disagree with renaming the field."
    When the checker asks for the worklist
    And the checker confirms the source at "https://www.federalregister.gov/eo-14434" exists as a primary "government record"
    And the checker confirms the source at "https://example.org/survey" exists as a primary "original paper"
    And the checker quotes "Agencies shall use the term Super Intelligence" from the source at "https://www.federalregister.gov/eo-14434" for passage 1
    And the checker quotes "Most researchers we surveyed disagree with renaming the field" from the source at "https://example.org/survey" for passage 2
    And the checker records the answers
    Then the procedure command succeeded
    And the current version records a passing citation check of 2 passages and 2 sources
    And the checklist item "fact_check" is "done"

  Scenario: Recording is refused when one component cannot be read, and the worklist lists it as uncovered
    Given the draft body is
      """
      Fact one is true.<Citation data={{ type: "webpage", title: "One", URL: "https://example.org/1" }} /> Fact two is true.<Citation data={{ type: "webpage", title: sourceTitle, URL: "https://example.org/2" }} />
      """
    And the Story's checklist exists
    And the source at "https://example.org/1" reads "Fact one is true, the source says so plainly."
    When the checker asks for the worklist
    Then the worklist lists 1 sources
    And the worklist lists as uncovered a "citation-component" on line 1
    When the checker answers every source as a primary "government record"
    And the checker quotes "Fact one is true, the source says so plainly" from the source at "https://example.org/1" for passage 1
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "a <Citation> component the check cannot read" for "uncovered line 1"
    And the current version records no citation check
    And the checklist item "fact_check" is "open"

  Scenario: Footnotes and reference-style links are uncovered too, and named
    Given the draft body is
      """
      The report found a rise in cases.[^1] See [the study][study] for more.

      [^1]: Annual report, page 4.
      [study]: https://example.org/study
      """
    When the checker asks for the worklist
    Then the worklist lists as uncovered a "footnote" on line 1
    And the worklist lists as uncovered a "reference-link" on line 1
    When the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "footnote" for "uncovered line 1"
    And the citation check found "reference-style link" for "uncovered line 1"

  Scenario: A source that redirects to a sign-in page is its own finding
    Given the draft body is
      """
      The leaderboard ranks the models.<Citation data={{ type: "webpage", title: "Arena", URL: "https://arena.ai/leaderboard" }} />
      """
    And the source at "https://arena.ai/leaderboard" redirects to "https://vercel.com/login?next=%2Fleaderboard" showing "Log in to Vercel. Continue with GitHub."
    When the checker asks for the worklist
    And the checker answers every source as a primary "organization's own report"
    And the checker quotes "The leaderboard ranks the models" from the source at "https://arena.ai/leaderboard" for passage 1
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "Source moved behind sign-in" for a scope starting "source component-"
    And the citation check found no "could not be read by a program" finding
    And the current version records no citation check

  Scenario: Text the checker pasted in is recorded as checker-supplied, with who supplied it
    Given the draft body is
      """
      The standard sets the limit.<Citation data={{ type: "webpage", title: "Standard", URL: "https://example.org/standard" }} />
      """
    And the source at "https://example.org/standard" refuses programs with 403
    When the checker asks for the worklist
    And the checker answers every source as a primary "organization's own report"
    And the checker gives the text of the source at "https://example.org/standard" reading "Section 4. The standard sets the limit at ten parts per million."
    And the checker quotes "The standard sets the limit at ten parts per million" from the source at "https://example.org/standard" for passage 1
    And the checker records the answers
    Then the procedure command succeeded
    And the source at "https://example.org/standard" is recorded as read from "checker-supplied text" supplied by "Editor"

  Scenario Outline: A quoted line matches past the differences between converters
    Given the draft body is
      """
      The agency made a ruling.<Citation data={{ type: "webpage", title: "Ruling", URL: "https://example.org/ruling" }} />
      """
    And the source at "https://example.org/ruling" reads "<source>"
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker quotes "<quote>" from the source at "https://example.org/ruling" for passage 1
    And the checker records the answers
    Then the procedure command succeeded

    Examples: curly versus straight quotes, dashes, white space, no-break spaces and the ellipsis character
      | source                                                              | quote                                                   |
      | The agency said it “will not appeal” the decision of the court.     | The agency said it "will not appeal" the decision       |
      | The agency doesn’t intend to appeal the decision of the court now.  | The agency doesn't intend to appeal the decision        |
      | The ruling covers 2020–2024 and the agency's whole rule-making set. | The ruling covers 2020-2024 and the agency's whole rule-making |
      | The agency made   a ruling on the   whole matter this year.    | The agency made a ruling on the whole matter this year  |
      | The agency made a ruling on the matter, and the court agreed with it. | The agency made a ruling … the court agreed with it   |

  Scenario: A quote that is not in the source shows the closest line found, with a similarity score
    Given the draft body is
      """
      The agency made a ruling.<Citation data={{ type: "webpage", title: "Ruling", URL: "https://example.org/ruling" }} />
      """
    And the source at "https://example.org/ruling" reads "Background text. The agency made a ruling on the whole matter this year. More text follows here."
    When the checker asks for the worklist
    And the checker answers every source as a primary "government record"
    And the checker quotes "The agency made a decision on the entire matter this year" from the source at "https://example.org/ruling" for passage 1
    And the checker records the answers
    Then the procedure command was refused saying "did not pass"
    And the citation check found "The closest line found in the source" for "passage p1"
    And the citation check found "The agency made a ruling on the whole matter this year." for "passage p1"

  Scenario: The guide and the unavailable error name the current commands
    Then the guide "checks" names "stories citations worklist" and "stories citations record"
    And the guide "checks" does not name "check-facts"
