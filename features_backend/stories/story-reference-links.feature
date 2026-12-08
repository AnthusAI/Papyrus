@backend @story-reference-links
Feature: An editor points a story to a Reference to read too
  Besides other stories, a story can point a reader to an accepted Reference: "read this source too". It is a looser association than citing or consulting
  the Reference, which stay the reporting trail. It is written by the site's shared writer (the command line links Stories to Stories only). It is the same `see_also` relation as between stories, but directional (story to Reference) and recorded as kind
  `item.reference-link`. Only accepted References can be linked, because only those are shown on the page: if any Reference is missing or not accepted
  the command stops with a plain message and writes nothing, and there is no override. A repeat writes nothing, and a link a person rejected is never
  revived by a writer. `papyrus stories show` lists the story's see-also References,
  `papyrus stories list-link-problems` judges them, and agents pass `see_also_references` to `papyrus_link_stories`. Nothing here reaches a real site, login or AWS.

  Background:
    Given a site with a story "A big story" and accepted, pending and rejected References

  Scenario: A rejected link is not revived
    Given the editor has already pointed the story to "ref-a"
    And a person rejected that link
    When the writer is asked to link the story to "ref-a" again
    Then the outcome is "rejected" and the stored link is unchanged

  Scenario: The story shows its see-also References
    Given the editor has already pointed the story to "ref-a"
    When the newsroom rows of the story are read
    Then the output lists the see-also Reference "Title ref-a"

  Scenario: An agent tool links accepted References and refuses the rest
    When an agent calls papyrus_link_stories with see_also_references "ref-a"
    Then the agent's link is written as derived
    And an agent call with "ref-b" and "ref-pending" is refused and writes nothing more

  Scenario: The audit judges story-to-Reference edges
    Given the editor has already pointed the story to "ref-a"
    And the Reference "ref-a" was later rejected and a hand-written "supersedes" edge points at it
    When the story links are checked
    Then it reports a "reference not accepted" problem and a "wrong predicate" problem and nothing else
