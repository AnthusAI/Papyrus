@checklist-gate
Feature: A citation prints an organization author whole and a person author inverted
  A source's author carries its kind in its shape: {family, given} is a person, printed "Zechner, M."; {literal} is a name printed whole, for an organization. A
  plain string says nothing about its kind, so it is printed as written and never split into given and family names (it was: "UK Parliament" printed "Parliament, U.").
  The save warns about each plain-string name so the author can say which it is.

  Background:
    Given a Story at the "copywriting" stage
    And the current version is number 3 and the outline marker is on version 2
    And the draft body is
      """
      The claim.[@one] The other claim.[@two]

      ::citations{format="apa"}
      """

  Scenario: An organization written as a literal name prints whole
    Given the front matter cites "one" with the authors [{"literal": "UK Parliament"}]
    And the front matter cites "two" with the authors [{"literal": "U.S. Government Accountability Office"}]
    When the body is rendered on a site whose citations setting is not declared
    Then the References entry 1 starts with "UK Parliament. (2025)"
    And the References entry 1 does not contain "Parliament, U."
    And the References entry 2 starts with "U.S. Government Accountability Office. (2025)"

  Scenario: A person written as a family and given name is inverted
    Given the front matter cites "one" with the authors [{"family": "Ptacek", "given": "Thomas H."}]
    And the front matter cites "two" with the authors [{"family": "Newsham", "given": "Timothy N."}]
    When the body is rendered on a site whose citations setting is not declared
    Then the References entry 1 starts with "Ptacek, T. H. (2025)"
    And the References entry 2 starts with "Newsham, T. N. (2025)"

  Scenario: People and an organization in one list each print by their kind
    Given the front matter cites "one" with the authors [{"family": "Ptacek", "given": "Thomas H."}, {"family": "Newsham", "given": "Timothy N."}, {"literal": "Cyber Security Agency"}]
    And the front matter cites "two" with the authors [{"literal": "Security, Committee for"}]
    When the body is rendered on a site whose citations setting is not declared
    Then the References entry 1 starts with "Ptacek, T. H., Newsham, T. N., &amp; Cyber Security Agency. (2025)"
    And the References entry 2 starts with "Security, Committee for. (2025)"

  Scenario: An organization with a comma or "of the" in its name stays whole
    Given the front matter cites "one" with the authors [{"literal": "Office of the Director of National Intelligence"}]
    And the front matter cites "two" with the authors [{"literal": "Group, The Prosecution"}]
    When the body is rendered on a site whose citations setting is not declared
    Then the References entry 1 starts with "Office of the Director of National Intelligence. (2025)"
    And the References entry 2 starts with "Group, The Prosecution. (2025)"

  Scenario: A plain string is printed as written, and the save says it has no kind
    Given the front matter cites "one" with the authors ["UK Parliament"]
    And the front matter cites "two" with the authors ["Mario Zechner"]
    When the body is rendered on a site whose citations setting is not declared
    Then the References entry 1 starts with "UK Parliament. (2025)"
    And the References entry 2 starts with "Mario Zechner. (2025)"
    When the body is derived with its front matter
    Then the save warns that "UK Parliament" is a plain string with no kind

  Scenario: Names with a kind raise no warning
    Given the front matter cites "one" with the authors [{"literal": "UK Parliament"}]
    And the front matter cites "two" with the authors [{"family": "Zechner", "given": "Mario"}]
    When the body is derived with its front matter
    Then the save has no warning about a name's kind
