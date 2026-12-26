Feature: An admin moves a corpus to and from the site's storage on their own sign-in
  Copying a corpus between this machine and the site's storage needed an AWS login. It now runs on the site's own sign-in for an admin, through the admin door, from the command line
  (which reads and writes the corpus folder) and from the hosted tools (which have no disk, so files travel as text). A sync is a dry run unless --apply is given, never deletes, and
  refuses to replace a file whose content differs, because the storage keeps no earlier version, unless --overwrite-changed is given.

  Scenario: A dry run lists what would be added and overwritten and writes nothing
    Given a B09 corpus with a new file, a changed file and an unchanged file
    When a B09 admin syncs to the cloud from the command line without --apply
    Then the B09 answer lists the new file as would-add and the changed file as refused
    And the B09 storage holds only what it held before

  Scenario: A changed file stops the sync before anything is written
    Given a B09 corpus with a new file, a changed file and an unchanged file
    When a B09 admin syncs to the cloud from the command line with --apply
    Then the B09 call is refused with "content differs"
    And the B09 storage holds only what it held before

  Scenario: The explicit flag replaces the changed file and still deletes nothing
    Given a B09 corpus with a new file, a changed file and an unchanged file
    When a B09 admin syncs to the cloud from the command line with --apply and --overwrite-changed
    Then the B09 storage holds the new text of the changed file and the new file
    And the B09 storage still holds the file that only it had

  Scenario: The hosted tools send the files as text
    Given a B09 empty corpus in storage
    When a B09 admin syncs the text of one file to the cloud from the hosted tools with --apply
    Then the B09 storage holds that file

  Scenario: The hosted tools cannot name a bucket or a path outside the corpus
    Given a B09 empty corpus in storage
    When a B09 admin asks the hosted tools to sync a file named "../outside.md"
    Then the B09 call is refused with "plain names"
    When a B09 admin asks the hosted tools to sync naming a bucket
    Then the B09 call is refused with "Unknown argument"
    And the B09 storage holds only what it held before

  Scenario: Sync from the cloud refuses a changed local file
    Given a B09 corpus in storage with a file that differs from the local one
    When a B09 admin syncs from the cloud on the command line with --apply
    Then the B09 call is refused with "content differs"
    And the B09 local file is unchanged

  Scenario Outline: An editor and an account in no group are refused and told why
    Given a B09 empty corpus in storage
    When a B09 non-admin <role> syncs the text of one file to the cloud from the hosted tools with --apply
    Then the B09 call is refused with "admin group"
    And the B09 storage holds only what it held before

    Examples:
      | role                  |
      | editor                |
      | account with no group |

  Scenario: An agent must quote the instruction it followed
    Given a B09 empty corpus in storage
    When a B09 admin's agent syncs the text of one file without quoting anyone
    Then the B09 call is refused with "quotes whose instruction"
    And the B09 storage holds only what it held before

  Scenario: The checks read the catalog in storage and say what the hosted tools did not look at
    Given a B09 corpus whose catalog is in storage and in the local folder
    When a B09 admin checks the corpus from the command line
    Then the B09 check says the catalog in storage has 1 item and the local folder matches
    When a B09 admin checks the corpus from the hosted tools
    Then the B09 check says the catalog in storage has 1 item and the local folder was not checked
