@backend @story-reference-links
Feature: A Reference linked to a Story shows on its Related findings rail, whichever tool linked it and whatever its role
  There is one way to tie a Reference to a Story: `papyrus stories references link <story> --reference <id>`, the same command on the command line and in the connector, with an optional
  `--role` label (consulted, cited, based_on, see_also or any short label) and `unlink` to take it back. It is stored as one `uses_evidence` relation from the Story to the Reference,
  so the Story page's Related findings rail has one place to look: every linked, accepted Reference in any role, except one the Story's own citations list already has, in the
  shared order of stars and recency. A link asks the site to render the published page again, as an unlink does, so the rail is right after a page refresh. The older story-to-Reference
  `see_also` link and the `see_also_references` field are gone, with no alias; `papyrus system content migrate-reference-links` moves what exists, once, and a dry run is its default.
  Nothing here reaches a real site, login or AWS.

  Background:
    Given a site with a published Story "A big story" and accepted, pending and rejected References

  Scenario: The command line and the connector store the same link
    When an editor links "ref-a" from the command line and an agent links "ref-b" from the connector
    Then both are stored as a Story-to-Reference "uses_evidence" link of the same kind, and only the Reference and who added it differ
    And the command line and the connector take the command "stories references link" from one registered definition, with the role optional

  Scenario: A role is an optional label, kept in one form
    When the editor links "ref-a" with no role and "ref-b" with the role "Background Reading"
    Then the stored roles are none and "background_reading"
    And linking "ref-a" again with the role "cited" changes its role and a link that is based_on is never weakened

  Scenario: A link asks the site to render the published page again, once
    When the editor links "ref-a" from the command line
    Then the Story's page is asked to render again
    And linking "ref-a" again asks for nothing more

  Scenario: The rail shows a linked Reference in any role
    Given the Story is linked to "ref-a" as cited, to "ref-b" with no role, to "ref-c" as based_on and to "ref-d" as "background"
    Then the rail shows "ref-a, ref-b, ref-c, ref-d" and each carries its role

  Scenario: A Reference that is pending or rejected is not shown
    Given the Story is linked to "ref-a", "ref-pending" and "ref-rejected"
    Then the rail shows "ref-a"

  Scenario: A cited Reference already in the citations list is not repeated
    Given the Story is linked to "ref-a" as cited and to "ref-b" as consulted
    And the Story's citations list holds the address of "ref-a"
    Then the rail shows "ref-b"

  Scenario: The rail follows the shared order, stars first and then recency
    Given the Story is linked to four References rated five, four and two stars and one unrated, the five-star one older than the four-star one
    Then the rail shows the five-star Reference, the four-star one, the unrated one and the two-star one in that order, with no star in what the page receives
    And with the site's weekly bucket a four-star Reference from today is above a five-star one from years ago

  Scenario: An unlinked Reference leaves the rail
    Given the Story is linked to "ref-a" as cited and to "ref-b" as consulted
    When the editor unlinks "ref-a"
    Then the rail shows "ref-b"
    And the Story's page is asked to render again

  Scenario: The old field is refused with no hint
    When an agent calls papyrus_link_stories with see_also_references "ref-a"
    Then the call is refused as an unknown argument and nothing is written

  Scenario: The backfill turns see-also links into Reference links and is safe to repeat
    Given the Story has an old see-also link to "ref-a" and "ref-b", and "ref-b" is already linked as cited
    When the operator runs the migration as a dry run
    Then it reports 2 see-also edges, 1 to link and 1 already linked, and writes nothing
    When the operator runs the migration with apply
    Then "ref-a" is linked with the role "see_also" carrying the old note, and "ref-b" is still cited
    And the old edges are retired and the rail shows "ref-a" and "ref-b"
    And running the migration again finds no see-also edge and writes nothing

  Scenario: A see-also edge left behind is flagged by the link check
    Given the Story has an old see-also link to "ref-a" and "ref-b", and "ref-b" is already linked as cited
    When the story links are checked
    Then it reports a "wrong predicate" problem for each old edge and nothing else
