Feature: A form submission is marked handled on an editor's or an admin's own sign-in
  The mark-submission-handled command runs from the command line and the hosted tools through the staff door. It needs no AWS login, and who handled the submission comes from
  the sign-in and never from the caller.

  Scenario Outline: An admin marks a submission handled from either surface
    Given a B07 door site with an open form submission
    When a B07 door admin marks the submission handled from <surface>
    Then the B07 door submission is handled by "ada@example.test"

    Examples:
      | surface          |
      | the command line |
      | the hosted tools |

  Scenario: An agent is recorded as acting for the person
    Given a B07 door site with an open form submission
    When a B07 door agent marks the submission handled on the instruction of "Ada"
    Then the B07 door submission is handled by "ada@example.test"
    And the B07 door audit record says an agent followed "Ada"

  Scenario Outline: An editor marks a submission handled from either surface
    Given a B07 door site with an open form submission
    When a B07 door editor marks the submission handled from <surface>
    Then the B07 door submission is handled by "edie@example.test"

    Examples:
      | surface          |
      | the command line |
      | the hosted tools |

  Scenario: An account in no staff group is refused and nothing is written
    Given a B07 door site with an open form submission
    When a B07 door account in no staff group marks the submission handled
    Then the B07 door call is refused and nothing is written
