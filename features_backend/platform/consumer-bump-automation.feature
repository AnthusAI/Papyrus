Feature: A Papyrus site gets a pull request when a new Papyrus release is out
  Every Papyrus site pins one Papyrus version in many places: both package.json files, both lockfiles, infra/site.json, the Python
  requirement, docs and tests. A scheduled workflow in each site calls the reusable workflow bump-consumer.yml, which runs
  infra/pipeline/bump_consumer.py. The script finds the newest version published on both PyPI and npm, rewrites every line that
  pins the current version, refreshes the lockfiles and opens "chore: bump Papyrus to X" with the release notes. A deploy can add only
  one DynamoDB index to a table, so when the jump changes more than one index on any existing table the pull request is a draft that
  says which tables need the bump staged. Every other bump pull request gets auto-merge (squash) switched on as it is opened, so it
  merges itself when the checks the integration branch requires pass, and a release reaches the site with no one waiting on each step.
  The script never merges directly: a pull request with nothing required of it would merge before CI ran, so it is left for a person.

  Scenario: A site that is already current gets no pull request
    Given a site repository pinned to Papyrus 1.2.0
    And PyPI and npm both publish 1.2.0 as their newest release
    When the bump runs
    Then no branch is pushed and no pull request is opened

  Scenario: The newest release on both registries is the target
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI publishes up to 1.2.0 and npm publishes up to 1.3.0
    When the bump runs
    Then a pull request titled "chore: bump Papyrus to 1.2.0" is opened against the integration branch

  Scenario: Every line that pins the current version moves, and other versions are left alone
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    When the bump runs
    Then infra/site.json, package.json, infra/package.json, requirements.txt and README.md pin 1.1.0
    And a comment about an earlier Papyrus 0.9.0 change still says 0.9.0
    And a line that pins 1.0.0 but does not name Papyrus still says 1.0.0

  Scenario: The pull request lists the releasing changes between the versions
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    When the bump runs
    Then the pull request body lists "feat: forum posts reach the edge"
    And the pull request body does not list "docs: reword the guide"

  Scenario: One new index on a table is a normal pull request
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    When the bump runs
    Then the pull request is not a draft
    And the pull request body says one deploy can carry the bump

  Scenario: Two new indexes on one existing table make a draft that names the table
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.2.0 as their newest release
    When the bump runs
    Then the pull request is a draft
    And the pull request body names the table "Reference" as needing a staged bump
    And the pull request body does not name the table "Brand" as needing a staged bump

  Scenario: A dry run reports and changes nothing
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.2.0 as their newest release
    When the bump is dry-run
    Then no branch is pushed and no pull request is opened
    And infra/site.json still pins 1.0.0

  Scenario: A bump merges itself once the required checks pass
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    And develop requires a status check
    When the bump runs
    Then auto-merge is enabled with a squash on the bump branch

  Scenario: Classic branch protection with a required check counts the same
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    And develop is protected with a required status check
    When the bump runs
    Then auto-merge is enabled with a squash on the bump branch

  Scenario: A draft bump is never set to merge
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.2.0 as their newest release
    And develop requires a status check
    When the bump runs
    Then the pull request is a draft
    And auto-merge is not asked for

  Scenario: A branch with no required checks is left for a person, because auto-merge would not wait for CI
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    When the bump runs
    Then auto-merge is not asked for
    And the bump says "has no required status checks"

  Scenario: A repository that does not allow auto-merge still gets its pull request
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    And develop requires a status check
    And the repository does not allow auto-merge
    When the bump runs
    Then a pull request titled "chore: bump Papyrus to 1.1.0" is opened against the integration branch
    And the bump says "Allow auto-merge"

  Scenario: A dry run does not touch auto-merge
    Given a site repository pinned to Papyrus 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    And develop requires a status check
    When the bump is dry-run
    Then auto-merge is not asked for

  Scenario: A generated build spec is regenerated with the new version, not only re-pinned
    Given a site repository pinned to Papyrus 1.0.0
    And the site's amplify.yml is the build spec Papyrus 1.0.0 generates for "cms-production"
    And PyPI and npm both publish 1.1.0 as their newest release
    When the bump runs
    Then amplify.yml is exactly what Papyrus 1.1.0 generates for "cms-production"
    And the bump says "Regenerated amplify.yml"

  Scenario: A hand-written build spec is only re-pinned
    Given a site repository pinned to Papyrus 1.0.0
    And the site's amplify.yml is hand-written and installs papyrus-newsroom 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    When the bump runs
    Then amplify.yml installs papyrus-newsroom 1.1.0 and is otherwise unchanged
    And the bump does not say "Regenerated amplify.yml"

  Scenario: A release npm does not serve yet is waited for before the build spec is regenerated
    npm lists a version in its registry a few minutes before `npx` and `npm view` can fetch it. On 2026-12-09 a bump that ran a
    minute after a release failed for that reason and passed when run again, so the bump now waits for npm instead.
    Given a site repository pinned to Papyrus 1.0.0
    And the site's amplify.yml is the build spec Papyrus 1.0.0 generates for "cms-production"
    And PyPI and npm both publish 1.1.0 as their newest release
    And npm view returns 1.1.0 only on its third try
    When the bump runs
    Then npm view was asked for "@anthusai/papyrus@1.1.0" 3 times
    And the bump says "Waiting for npm to serve @anthusai/papyrus@1.1.0"
    And amplify.yml is exactly what Papyrus 1.1.0 generates for "cms-production"

  Scenario: A release npm never serves within the wait stops the bump with a clear message
    Given a site repository pinned to Papyrus 1.0.0
    And the site's amplify.yml is the build spec Papyrus 1.0.0 generates for "cms-production"
    And PyPI and npm both publish 1.1.0 as their newest release
    And npm view never returns 1.1.0
    When the bump runs with a 1 second npm wait and fails
    Then the bump fails saying "npm view still did not return it after 1 seconds"
    And no branch is pushed and no pull request is opened

  Scenario: An npm error other than "not found yet" stops the bump at once, without retrying
    Given a site repository pinned to Papyrus 1.0.0
    And the site's amplify.yml is the build spec Papyrus 1.0.0 generates for "cms-production"
    And PyPI and npm both publish 1.1.0 as their newest release
    And npm view fails with "npm error code EAI_AGAIN"
    When the bump runs and fails
    Then the bump fails saying "npm error code EAI_AGAIN"
    And npm view was asked for "@anthusai/papyrus@1.1.0" 1 times
    And no branch is pushed and no pull request is opened

  Scenario: When the new release cannot print the build spec, the failure carries papyrus-infra's own error
    Given a site repository pinned to Papyrus 1.0.0
    And the site's amplify.yml is the build spec Papyrus 1.0.0 generates for "cms-production"
    And PyPI and npm both publish 1.1.0 as their newest release
    And papyrus-infra 1.1.0 fails with "Error: infra/site.json has no field appShell"
    When the bump runs and fails
    Then the bump fails saying "papyrus-infra 1.1.0 could not print the cms-production build spec"
    And the bump fails saying "Error: infra/site.json has no field appShell"
    And no branch is pushed and no pull request is opened

  Scenario: A site with a hand-written build spec does not wait for npm
    Given a site repository pinned to Papyrus 1.0.0
    And the site's amplify.yml is hand-written and installs papyrus-newsroom 1.0.0
    And PyPI and npm both publish 1.1.0 as their newest release
    When the bump runs
    Then npm view was asked for "@anthusai/papyrus@1.1.0" 0 times
