Feature: The editorial policy verbs run on the caller's own sign-in from the command line and the hosted tools
  Seven verbs of work item A10 (show the policy pack, list, import a starter pack, import a style profile, ensure the defaults, add from a pack and export) run their
  existing function through the one registered command, on the caller's own client, with no AWS call. An editor reads policies; only an admin writes them. A caller
  below the stated role is refused with one plain message.

  Scenario: An admin imports a starter pack and an editor lists the same policies on both surfaces
    Given an A10 site whose admin group writes editorial policies
    When an A10 admin imports the starter pack "plain-language"
    And an A10 editor lists the policies from the command line and from the hosted tools
    Then both A10 answers are the same and name "plain-language" policies

  Scenario: An editor is refused a policy write
    Given an A10 site whose admin group writes editorial policies
    When an A10 editor imports the starter pack "plain-language" from the hosted tools
    Then the A10 call is refused as a verb for the admin group
    And the A10 site holds no policy

  Scenario: A style profile travels as text and the export comes back as text
    Given an A10 site whose admin group writes editorial policies
    When an A10 admin imports a style profile that avoids "synergy"
    And an A10 editor exports the policies from the hosted tools
    Then the A10 export is a policy pack that holds the "avoid-lexicon" policy

  Scenario: An agent writing a policy must quote the instruction it followed
    Given an A10 site whose admin group writes editorial policies
    When an A10 agent of an admin imports the starter pack "plain-language" without quoting an instruction
    Then the A10 call is refused as missing the instruction it followed
