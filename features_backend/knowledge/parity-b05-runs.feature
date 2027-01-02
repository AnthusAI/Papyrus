Feature: Editors see what the knowledge runs cost on their own sign-in
  Listing the cloud knowledge runs needed an AWS login. The staff door now reads this publication's own run ledger for an editor or an admin, from the command line and the hosted
  tools, and shows the same figures as before. Undoing a run and restoring it are for the site's admin, on the admin's own sign-in.

  Scenario Outline: Editors and admins see the run costs from either surface
    Given a B05 runs site whose ledger holds two runs of its own and one of another publication
    When a B05 runs <role> lists the runs from <surface>
    Then the B05 runs listing is what the direct command prints and names no other publication

    Examples:
      | role   | surface          |
      | editor | the command line |
      | editor | the hosted tools |
      | admin  | the command line |
      | admin  | the hosted tools |

  Scenario: An account with no staff group is refused and told why
    Given a B05 runs site whose ledger holds two runs of its own and one of another publication
    When a B05 runs account with no group lists the runs from the hosted tools
    Then the B05 runs call is refused with "Only a site's editors and admins may use this door" and the ledger is not read

  Scenario: Another publication's runs are refused
    Given a B05 runs site whose ledger holds two runs of its own and one of another publication
    When a B05 runs editor lists the runs of another publication
    Then the B05 runs call is refused with "only its own publication's knowledge runs" and the ledger is not read

  Scenario: An operator with AWS credentials reads the ledger directly
    Given a B05 runs site whose ledger holds two runs of its own and one of another publication
    When a B05 runs operator lists the runs with AWS credentials
    Then the B05 runs listing is what the direct command prints and names no other publication
    And the B05 runs door was never asked

  Scenario: An admin undoes a run and an editor may not
    Given a B05 runs site with a run that made two Items
    When a B05 runs editor undoes the run
    Then the B05 runs call is refused with "admin group" and no Item changed
    When a B05 runs admin undoes the run
    Then the B05 runs Items are retired and the page a person made stays live
