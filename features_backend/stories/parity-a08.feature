Feature: Story tools run from the command line and the hosted tools on the caller's own sign-in
  Measuring text, listing link problems, correcting a translation, importing an edition, raising the rating review, repairing version records and linking References in bulk
  run the function they always ran, on the signed-in caller's token and with no AWS call. A caller below the stated role is refused with one plain message, and the record of
  who acted names the person and, when an agent ran it, the agent and whose instruction it followed.

  Scenario: An editor measures a draft sent as text
    Given a signed-in editor on a site that cannot reach AWS
    When the editor measures the draft "One sentence here. Another one follows." in English
    Then the Story tool answer succeeds and reports 6 words

  Scenario: Only an admin repairs version records
    Given a signed-in editor on a site that cannot reach AWS
    When the editor repairs the versions of the Story "story-1"
    Then the call is refused as for the site's admin group
    And the record of who acted names the person "ed@example.test" as refused

  Scenario: An agent repairing versions for an admin quotes the instruction it followed
    Given a signed-in admin on a site that cannot reach AWS
    When the admin's agent repairs the versions of the Story "story-1" on the instruction of "Ada" quoting "repair it"
    Then the repair runs on the admin's own client
    And the record of who acted names the agent "agent-1" for the person "ed@example.test" on the instruction of "Ada"

  Scenario: The hosted tools refuse a flag that chooses a sign-in
    Given a signed-in editor on a site that cannot reach AWS
    When the editor lists link problems with the flag "auth" on the hosted tools
    Then the Story tool call is refused as not available on the hosted tools
