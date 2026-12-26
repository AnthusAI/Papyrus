Feature: Builds and Markus files run on the caller's own sign-in
  The staging build of work item B08 starts from the command line and the hosted tools through the site's own requestStagingBuild mutation. Importing Markus files and
  exporting the published items work on a folder of the caller's own computer, so they run from the command line on the sign-in and the hosted tools refuse them. None
  reaches AWS.

  Scenario: An admin starts the staging build and both surfaces answer the same
    Given a B08 site with an admin signed in
    When a B08 admin starts the staging build from the command line and from the hosted tools
    Then both B08 answers are the same and name the job "7"
    And the B08 site started a build twice and the audit record names "ada@example.test"

  Scenario: An editor may not start a build
    Given a B08 site with an editor signed in
    When a B08 editor starts the staging build from the hosted tools
    Then the B08 call is refused mentioning "admin group"
    And the B08 site started no build

  Scenario: An account in no group is refused an import
    Given a B08 site with an account in no group signed in
    When a B08 account in no group imports a folder from the command line
    Then the B08 call is refused mentioning "admin group"

  Scenario: Importing only creates until replace is given
    Given a B08 site with an admin signed in
    When a B08 admin imports a folder titled "First", then the same Story titled "Second" without replace
    Then the B08 site holds the Story titled "First"

  Scenario: The hosted tools do not import
    Given a B08 site with an admin signed in
    When a B08 admin imports a folder from the hosted tools
    Then the B08 call is refused mentioning "runs from the command line"
