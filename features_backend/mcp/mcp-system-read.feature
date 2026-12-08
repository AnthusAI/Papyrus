Feature: Only the site's admin group reads the system through the papyrus tool
  The papyrus system commands read how the site is built, deployed and paid for. Over the hosted tools they are for the site's admin group: an editor is
  told which group, never sees the system group in help, and cannot run an operator command at all. The write tool refuses a read. A token that names another
  tenant is not this site's admin.

  Scenario: An admin reads deployment status through the read tool
    Given a site that has turned on the unified tools and has its builds configured
    And the person's sign-in carries the group "admin"
    And the build service reports a successful release job
    When the person runs "system deployments status --limit 3" on the read tool
    Then the answer lists the "cms" build with its job "7" as "SUCCEED"
    And the build service was asked for 3 jobs

  Scenario: An editor asking for system costs is refused and told the admin group
    Given a site that has turned on the unified tools and has its builds configured
    And the site's cost ledger is configured
    And the person's sign-in carries the group "editor"
    When the person runs "system costs summary" on the read tool
    Then the answer is the error "forbidden" naming the site's admin group
    And nothing was read from the build service or the ledger

  Scenario: An editor's help does not list the system group
    Given a site that has turned on the unified tools and has its builds configured
    And the person's sign-in carries the group "editor"
    When the person runs "help" on the read tool
    Then the help lists the stories group and not the system group

  Scenario: The write tool refuses a system read
    Given a site that has turned on the unified tools and has its builds configured
    And the person's sign-in carries the group "admin"
    When the person runs "system config show" on the write tool
    Then the answer is the error "wrong_tool" naming the read tool

  Scenario: A CLI-only operator command is refused over the tools
    Given a site that has turned on the unified tools and has its builds configured
    And the person's sign-in carries the group "admin"
    When the person runs "system pages project --all" on the write tool
    Then the answer is the error "unavailable"

  Scenario: A token for another tenant is not an admin
    Given a site that has turned on the unified tools and has its builds configured
    And the site serves the tenant "news"
    And the person's tenant sign-in for "elsewhere" carries the group "admin"
    When the person runs "system deployments status" on the read tool
    Then the answer is the error "forbidden" naming the site's admin group
