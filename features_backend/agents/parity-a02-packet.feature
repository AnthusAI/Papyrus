Feature: A reporting packet is applied on an editor's or an admin's own sign-in
  The apply-reporting-packet command runs from the command line and the hosted tools with no AWS login. The site lets no person's token write a Message, so the staff door keeps the
  packet's Message. It names the person from the sign-in, and it changes no Message that is not a reporting packet.

  Scenario Outline: An editor and an admin apply a packet from either surface
    Given an A02 packet site with an Assignment and an open form submission
    When an A02 packet <role> applies a packet from <surface>
    Then the A02 packet is stored once and names "<person>"

    Examples:
      | role   | surface          | person            |
      | editor | the command line | edie@example.test |
      | editor | the hosted tools | edie@example.test |
      | admin  | the command line | ada@example.test  |
      | admin  | the hosted tools | ada@example.test  |

  Scenario: An agent is recorded as acting for the person
    Given an A02 packet site with an Assignment and an open form submission
    When an A02 packet agent of an editor applies a packet
    Then the A02 packet is stored once and names "edie@example.test"
    And the A02 packet record says an agent acted for that person

  Scenario: An account in no staff group is refused with the reason
    Given an A02 packet site with an Assignment and an open form submission
    When an A02 packet account in no staff group applies a packet
    Then the A02 packet call is refused because "Only a site's editors and admins may use this door" and nothing is written

  Scenario: The id of another Message is refused and that Message stays as it was
    Given an A02 packet site with an Assignment and an open form submission
    When an A02 packet editor applies a packet under the id of the form submission
    Then the A02 packet call is refused because "is not a reporting packet of this site, so it was not changed" and nothing is written
