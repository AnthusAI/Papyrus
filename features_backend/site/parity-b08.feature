Feature: Builds and Markus files run on the caller's own sign-in
  The staging build of work item B08 starts from the command line and the hosted tools through the site's own requestStagingBuild mutation. Importing Markus files and
  exporting the published items keep their folder form on the command line; the hosted tools take and return the same files as inline text in one bundle. None reaches AWS.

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

  Scenario: The hosted tools import the files given as bundle text
    Given a B08 site with an admin signed in
    When a B08 admin imports the files of a folder titled "Hosted" as bundle text from the hosted tools
    Then the B08 site holds the Story titled "Hosted"

  Scenario: The hosted tools answer an export with the files as content
    Given a B08 site with an admin signed in
    When a B08 admin imports a folder titled "Exported" from the command line
    And a B08 admin exports the items from the hosted tools
    Then the B08 export answer carries "articles/hello.md" with the text "Exported"

  Scenario: The hosted tools refuse a folder path on the caller's computer
    Given a B08 site with an admin signed in
    When a B08 admin imports a folder from the hosted tools
    Then the B08 call is refused mentioning "folder on your own computer"
