Feature: Edition planning, dispatch and purge and the idea decision export run from the command line and the hosted tools on the caller's own sign-in
  Planning an edition, dispatching its research and reporting, purging editions and exporting the editors' decisions on ideas run the function they always ran, on the signed-in
  caller's token and with no AWS call. A caller below the stated role is refused with one plain message, and the record of who acted names the person and, when an agent ran
  it, the agent and whose instruction it followed.

  Scenario: An editor plans an edition
    Given an A09 signed-in editor on a site that cannot reach AWS
    When the A09 editor plans the edition of "2026-12-08"
    Then the A09 answer succeeds and is a dry run plan
    And the A09 site was read on the editor's own client and nothing was written

  Scenario: Only an admin purges editions
    Given an A09 signed-in editor on a site that cannot reach AWS
    When the A09 editor purges every edition
    Then the A09 call is refused as for the site's admin group
    And the A09 record of who acted names the person "ed@example.test" as refused

  Scenario: A purge is a dry run until it is confirmed
    Given an A09 signed-in admin on a site that cannot reach AWS
    And the A09 site holds the edition "2026-12-08"
    When the A09 admin purges every edition without confirming
    Then the A09 answer says the purge was skipped and no edition was deleted
    When the A09 admin purges every edition and confirms
    Then the A09 edition was deleted

  Scenario: An agent purging for an admin quotes the instruction it followed
    Given an A09 signed-in admin on a site that cannot reach AWS
    When the A09 admin's agent purges every edition on the instruction of "Ada" quoting "purge it"
    Then the A09 record of who acted names the agent "agent-1" for the person "ed@example.test" on the instruction of "Ada"

  Scenario: An agent purging with no instruction is refused
    Given an A09 signed-in admin on a site that cannot reach AWS
    When the A09 admin's agent purges every edition without an instruction
    Then the A09 call is refused for want of an instruction
