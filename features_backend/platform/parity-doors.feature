Feature: Two server doors do what used to need an AWS login
  Some newsroom work needed a person's AWS login. Two mutations take its place: a staff door and an admin door, each a small function with its own narrow rights.
  A door trusts nothing the caller says about itself. It takes the role and the tenant from the token, refuses while the newsroom is on hold, leaves an audit record
  of every call it starts, and runs one request once.

  Background:
    Given a newsroom with an open form submission

  Scenario: An admin marks a submission handled
    When an admin marks the submission handled through the staff door
    Then the submission is handled and names the admin from the token
    And the audit records say it started and was done, and hold none of the note

  Scenario: An editor marks a submission handled
    When an editor marks the submission handled through the staff door
    Then the submission is handled and names the editor from the token

  Scenario Outline: A caller in no staff group is refused at both doors
    When <caller> marks the submission handled through the staff door
    Then the door refuses with "not_authorized" and nothing is written
    When <caller> asks the admin door what it can do
    Then the door refuses with "not_authorized" and nothing is written

    Examples:
      | caller                       |
      | a reader                     |
      | the procedure runner's role  |

  Scenario: The admin door refuses an editor
    When an editor asks the admin door what it can do
    Then the door refuses with "not_authorized" and nothing is written

  Scenario: The staff door admits an editor to an operation that says editors may run it
    Given a test operation on the staff door that editors may run
    When an editor runs the test operation
    Then the test operation ran once

  Scenario: An admin asks what the doors can do here
    When an admin asks the admin door what it can do
    Then every operation is listed, with the staff door open to editors and the admin door to admins only

  Scenario Outline: A hold, or a hold that cannot be read, stops the door
    Given <hold>
    When an admin marks the submission handled through the staff door
    Then the door refuses with "<code>" and nothing is written

    Examples:
      | hold                                         | code             |
      | the newsroom is on hold                      | newsroom_on_hold |
      | whether the newsroom is on hold is not known | hold_unknown     |

  Scenario: The same request sent twice runs once
    When an admin marks the submission handled through the staff door
    And the same request is sent again
    Then the door says the request was already received
    And the submission was written once

  Scenario: The tenant comes from the token and never from the input
    When an admin marks the submission handled and names a tenant in the input
    Then the door refuses with "invalid_input" and nothing is written

  Scenario: On a shared stack a tenant's admin cannot reach another tenant's submission
    Given a shared stack where the submission belongs to another tenant
    When an admin of one tenant marks the submission handled through the staff door
    Then the door says there is no such submission

  Scenario: An agent's admin write says whose instruction it followed
    Given a test operation on the staff door that only admins may run
    When an agent of an admin runs the admin test operation without an instruction
    Then the door refuses with "invalid_input" and nothing is written
