@backend
Feature: A new Concept is checked for near-duplicates from the indexes
  Creating a Concept on the signed-in editor lane (and the operator command) warns when the name looks like an existing Concept of the same kind: an acronym and
  the name it abbreviates, a surname and the one full name that has it, a whole-word start or end of an organization's name. Those rules once compared the
  name with every Concept of the kind. The stream consumer now files each name of an accepted Concept under the keys the rules look under (ConceptMatchKey
  rows), so the create makes a few index queries and reads no table. Editors and agents get the same check. (docs/concept-fuzzy-duplicates.md; an in-memory
  site that refuses every whole-table read.)

  Background:
    Given a site whose Concept table cannot be listed

  Scenario: An editor creating an acronym is warned of the name it abbreviates
    Given the accepted Concept of kind organization "National Transportation Safety Board" is filed
    When an editor tries to create the organization "NTSB"
    Then the Concept create is refused with a warning that it looks like "National Transportation Safety Board"
    And the Concept table was never listed

  Scenario: The long name is warned of the acronym that exists
    Given the accepted Concept of kind organization "NTSB" is filed
    When an editor tries to create the organization "National Transportation Safety Board"
    Then the Concept create is refused with a warning that it looks like "NTSB"

  Scenario: A surname is warned of the one person who has it, and not of two
    Given the accepted Concept of kind person "Elon Musk" is filed
    When an editor tries to create the person "Musk"
    Then the Concept create is refused with a warning that it looks like "Elon Musk"
    When the accepted Concept of kind person "Ted Musk" is filed
    And an editor tries to create the person "Musk"
    Then the Concept is made

  Scenario: An organization name that starts or ends another's is warned
    Given the accepted Concept of kind organization "Redwood Research" is filed
    When an editor tries to create the organization "Redwood"
    Then the Concept create is refused with a warning that it looks like "Redwood Research"

  Scenario: A rename moves the filing
    Given the accepted Concept of kind organization "National Transportation Safety Board" is filed
    When the Concept "National Transportation Safety Board" is renamed "Transportation Board"
    And an editor tries to create the organization "NTSB"
    Then the Concept is made

  Scenario: Concepts that exist before the consumer was deployed are filed by the backfill
    Given the accepted Concept of kind organization "National Transportation Safety Board" exists but is not filed
    When the label backfill is applied
    And an editor tries to create the organization "NTSB"
    Then the Concept create is refused with a warning that it looks like "National Transportation Safety Board"

  Scenario: A caller who says the Concept is a different thing goes past a fuzzy warning
    Given the accepted Concept of kind organization "Open Source" is filed
    When an editor tries to create the organization "Open Source Initiative"
    Then the Concept create is refused with a warning that it looks like "Open Source"
    And the refusal says how to go on: add the name as an alias, or repeat with --distinct-from "organization--open-source"
    When an editor tries to create the organization "Open Source Initiative" distinct from "organization--open-source"
    Then the Concept is made

  Scenario: Saying a Concept is different never overrides a same-name clash
    Given the accepted Concept of kind organization "NTSB" is filed
    When an editor tries to create the organization "The NTSB" distinct from "organization--ntsb"
    Then the Concept create is refused with a warning that it looks like "NTSB"
