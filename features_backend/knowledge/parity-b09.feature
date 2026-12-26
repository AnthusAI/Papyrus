Feature: An admin publishes a workstation run on their own sign-in
  Importing a workstation run's clusters and Concepts needed an AWS login. It now runs on the site's own sign-in for an admin, from the command line (which reads the run's files from
  disk) and from the hosted tools (which take each file as text). Without --apply it is a dry run and writes nothing.

  Scenario Outline: An admin previews and then imports a run from either surface
    Given a B09 site with one published Story and a run that names one Concept
    When a B09 admin previews the run from <surface>
    Then the B09 preview says it is a dry run and nothing was written
    When a B09 admin imports the run from <surface>
    Then the B09 site holds the Concept the run named

    Examples:
      | surface          |
      | the command line |
      | the hosted tools |

  Scenario Outline: An editor and an account in no group are refused and told why
    Given a B09 site with one published Story and a run that names one Concept
    When a B09 non-admin <role> imports the run from the hosted tools
    Then the B09 call is refused with "admin group" and nothing was written

    Examples:
      | role                  |
      | editor                |
      | account with no group |

  Scenario: An agent must quote the instruction it followed, and the record names the person and the agent
    Given a B09 site with one published Story and a run that names one Concept
    When a B09 admin's agent imports the run without quoting anyone
    Then the B09 call is refused with "quotes whose instruction" and nothing was written
    When a B09 admin's agent imports the run quoting the admin
    Then the B09 audit record names the admin, the agent and the quote
    And the B09 site holds the Concept the run named

  Scenario: A hosted call cannot choose another site or carry a file from this machine
    Given a B09 site with one published Story and a run that names one Concept
    When a B09 admin asks the hosted tools to import the run into another tenant
    Then the B09 call is refused with "Unknown argument" and nothing was written
    When a B09 admin asks the hosted tools to import the run with a ledger file
    Then the B09 call is refused with "--monitor-ledger" and nothing was written
