Feature: The session and system reads run on the caller's own sign-in from the command line and the hosted tools
  The eight verbs of work item A15 (links, whoami, the access and schema checks, the published list, the address check and the two procedure guards) run their
  existing function through the one registered command, on the caller's own client, with no AWS call. A caller below the stated role is refused with one plain
  message, and the record of who acted names the person.

  Scenario: The schema check answers the same on the command line and the hosted tools
    Given an A15 site whose Item type has the fields "id" and "title"
    When an A15 editor runs "system config check-schema" for the type "Item" from the command line and from the hosted tools
    Then both A15 answers are the same and end with the line "schema-check	ok	true"

  Scenario: The access check names no AWS identity for a signed-in caller
    Given an A15 site whose Item type has the fields "id" and "title"
    When an A15 editor runs "system config check-access" from the hosted tools
    Then the A15 answer says no AWS credentials are used

  Scenario: Who am I answers with the person and the role the server sees
    Given an A15 site whose Item type has the fields "id" and "title"
    When an A15 editor runs "whoami" from the hosted tools
    Then the A15 answer names the subject "ed@example.test" with the role "editor"

  Scenario: An editor is refused the address check
    Given an A15 site whose Item type has the fields "id" and "title"
    When an A15 editor runs "system pages verify-addresses" from the hosted tools
    Then the A15 call is refused as a verb for the admin group

  Scenario: The hosted tools refuse an address that is not on the public internet
    Given an A15 site whose Item type has the fields "id" and "title"
    When an A15 admin checks the address "http://localhost:5492" from the hosted tools
    Then the A15 call is refused as not an https address on the public internet
