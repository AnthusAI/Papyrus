@backend @linked-reference-acceptance
Feature: A Reference someone links to something is accepted
  Linking a Reference to a Story, tagging it with a concept, or linking it to another Reference means an editor is using it, so the
  newsroom stops asking whether to accept it. Every write of a link reaches the SemanticRelation table's stream, whoever made it: the
  console, a command, an MCP tool or an import. The consumer of that stream accepts each pending Reference at either end of a new link,
  recorded as "auto:linked" with a rule vote, so the Cyclotron never learns from it as an editor's label and an editor can still Reject
  it. Machine bookkeeping is not a link: a Cyclotron decision, a quality rating, an extracted mention, a summary or a suggested link
  nobody confirmed leaves the Reference pending. A Reference already accepted, rejected or archived is left as it is. For References
  linked before this rule, "papyrus references accept-linked" applies the same rule to a corpus. The backend is a fake.

  Background:
    Given the newsroom holds a pending Reference "ref-a" in corpus "knowledge-corpus-site"

  Scenario: Citing a pending Reference in a Story accepts it
    When the relation stream delivers a new current "uses_evidence" link from Story "story-1" to "ref-a"
    Then "ref-a" now stands accepted by "auto:linked" with a rule vote
    And the acceptance reason says it is linked to Story "story-1" by "uses_evidence"
    And the linked acceptance moves the newsroom summary by 1 Reference of "knowledge-corpus-site" from pending to accepted

  Scenario: Tagging a pending Reference with a concept accepts it
    When the relation stream delivers a new current "tagged_with" link from "ref-a" to concept "concept-9"
    Then "ref-a" now stands accepted by "auto:linked" with a rule vote

  Scenario: A link between two References accepts both
    Given the newsroom holds a pending Reference "ref-b" in corpus "knowledge-corpus-site"
    When the relation stream delivers a new current "cites" link from "ref-a" to Reference "ref-b"
    Then "ref-a" now stands accepted by "auto:linked" with a rule vote
    And "ref-b" now stands accepted by "auto:linked" with a rule vote

  Scenario: A suggested link nobody confirmed leaves the Reference pending
    When the relation stream delivers a new suggested "related_to" link from "ref-a" to concept "concept-9"
    Then "ref-a" still stands pending

  Scenario: A machine's decision about a Reference is not a link
    When the relation stream delivers a new current "relevance_decision_is" link from "ref-a" to concept "include"
    Then "ref-a" still stands pending

  Scenario: A link from a classifier is not a link a person made
    When the relation stream delivers a new current "tagged_with" link from "ref-a" to concept "concept-9" written by classifier "auto:vector"
    Then "ref-a" still stands pending

  Scenario: A rejected Reference still stands rejected when someone links it
    Given "ref-a" was rejected earlier by an editor
    When the relation stream delivers a new current "uses_evidence" link from Story "story-1" to "ref-a"
    Then "ref-a" still stands rejected

  Scenario: The backfill accepts linked pending References and leaves unlinked ones alone
    Given the newsroom holds a pending Reference "ref-b" in corpus "knowledge-corpus-site"
    And Story "story-1" already uses the source "ref-a"
    When the linked-reference backfill runs for corpus "knowledge-corpus-site"
    Then "ref-a" now stands accepted by "auto:linked" with a rule vote
    And "ref-b" still stands pending
    And the linked-reference backfill reports 2 pending, 1 linked and 1 accepted

  Scenario: A dry run of the backfill accepts nothing
    Given Story "story-1" already uses the source "ref-a"
    When the linked-reference backfill runs for corpus "knowledge-corpus-site" as a dry run
    Then "ref-a" still stands pending
    And the linked-reference backfill reports 1 pending, 1 linked and 1 accepted
