Feature: After a release, one read-only command runs the checks that prove it
  Promises to verify after a deploy used to live in chat. They are a list in infra/pipeline/post-release-checks.yaml, each naming the pull request it proves, and
  papyrus system release verify runs the ones that apply and prints pass, fail or manual with the evidence. It changes nothing. The release owner runs it after
  every release (docs/releasing.md).

  Scenario: A command check passes when it answers in time
    Given a checks file with a check that "papyrus --site {site} announcements history list" answers within 25 seconds
    And the command answers with exit code 0
    When the release owner verifies the release for the site "mom.example"
    Then the release check passes
    And the evidence shows the command that ran

  Scenario: A command check fails when the command fails
    Given a checks file with a check that "papyrus --site {site} announcements history list" answers within 25 seconds
    And the command answers with exit code 1
    When the release owner verifies the release for the site "mom.example"
    Then the release check fails
    And the command exits with status 1

  Scenario: A help check fails when the verb is not listed
    Given a checks file with a check that the help lists "stories citations worklist"
    And the command answers with exit code 0 and the output "stories show"
    When the release owner verifies the release for the site "anth.example"
    Then the release check fails

  Scenario: A manual check is never a pass
    Given a checks file with a manual check
    When the release owner verifies the release for the site "mom.example"
    Then the release check is manual

  Scenario: A log search with no match passes and one with a match fails
    Given a checks file with a log check for "AccessDenied" in the log groups starting "/aws/test/"
    And the log group "/aws/test/one" holds the message "AccessDenied for the role"
    When the release owner verifies the release for the site "mom.example"
    Then the release check fails
    And the evidence shows the message "AccessDenied for the role"

  Scenario: Checks for another site are left out
    Given a checks file with a check for the site "other.example" and a check for all sites
    When the release owner verifies the release for the site "mom.example"
    Then only the check for all sites ran

  Scenario: Checks for changes older than the named version are left out
    Given a checks file with a check since version "5.100.0" and a check since version "5.140.0"
    When the release owner verifies the release since version "5.130.0"
    Then only the check since version "5.140.0" ran
