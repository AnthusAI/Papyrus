Feature: A local test run only counts when the installed packages match the lock files
  scripts/ci-local runs against a shared Poetry virtualenv and a node_modules it never installs into. When those drift from poetry.lock and
  package-lock.json (a shared virtualenv had tactus 0.53.4 while the lock pins 0.56.0), a local pass says nothing about what ships. So the
  run compares them first, and a report only vouches for the code when that comparison passed.
  These scenarios are checked by procedures/newsroom/tests/test_ci_lock_check.py and test_ci_status.py.

  Scenario: A drifted virtualenv stops the run before any group
    Given the virtualenv has tactus 0.53.4 and poetry.lock pins 0.56.0
    When scripts/ci-local runs, or scripts/ci-local --doctor
    Then no group runs and each mismatched package is listed with its installed and locked version, followed by the exact sync command

  Scenario: Only what CI installs is compared
    Given poetry.lock packages in groups, extras or platforms that CI does not install
    Then they are not compared, and the top-level packages of package-lock.json are compared with node_modules

  Scenario: --sync brings the installs in step first
    When scripts/ci-local --sync runs
    Then it runs poetry install --sync with the CI extras, installs the package itself from the main checkout, then npm ci where node_modules is out of step, and compares again before any group

  Scenario: The report records the lock check
    When scripts/ci-local --report writes its file
    Then the file says whether the lock check passed

  Scenario: A report whose lock check did not pass posts nothing
    Given a report with every group passing but no passing lock check
    When ci_status turns it into statuses
    Then neither ts nor python is posted, and the reason names the lock check

  Scenario: A package locked at two versions matches either one
    Given poetry.lock lists click at 8.3.1 and 8.4.1 for different markers
    Then an installed 8.3.1 or 8.4.1 is not a mismatch, and any other version is reported as "8.3.1 or 8.4.1"

  Scenario: --sync reaches the shared virtualenv from any worktree
    When scripts/ci-local --sync or --sync-only runs in a worktree
    Then poetry installs into the shared virtualenv by its own path, also when conda's base environment is active, and not into a new one

  Scenario: Console scripts keep an interpreter that exists
    Given a virtualenv whose pytest was installed through a temporary link that is gone, so it fails with "bad interpreter"
    When scripts/ci-local --doctor runs
    Then it names the script, and after scripts/ci-local --sync every console script starts with the virtualenv's own Python

  Scenario: The package itself is installed, as in CI
    Given a virtualenv without papyrus-newsroom, in which the CLI calls itself version 0.0.0+source
    When scripts/ci-local runs, or scripts/ci-local --doctor
    Then the missing package is listed with the sync command that installs it

  Scenario: A Node that is too old for the suite stops the run
    Given Node 22.12.0, with which two test files fail that pass with 22.24.0
    When scripts/ci-local runs, or scripts/ci-local --doctor
    Then no group runs and the message names the installed version and the version the suite needs
