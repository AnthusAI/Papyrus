Feature: Deploy the app-shell stack from a local checkout behind the typed change-set confirmation
  The per-site app-shell CDK stack is an infrastructure change like any other: it is always shown and needs a deliberate confirmation
  (decided by Ryan). A person at a terminal runs `python infra/pipeline/stack_deploy.py app-shell-local --site infra/site.json --stack-name NAME` from the
  site's repository. It uses the preflight and the deployer of local operator mode (features/account-pipeline-local.feature): one implementation of the
  Remove/Replace review and of the typed confirmation. The GitHub Actions workflow app-shell-deploy.yml is unchanged.
  These scenarios are checked by procedures/newsroom/tests/test_app_shell_local.py.

  Scenario: The change set is shown and executes only after the typed name
    Given an operator with the account SSO profile and a current checkout of the site's repository
    When they run the app-shell-local command
    Then the stack is synthesized, the CDK creates the change set with the prepare-change-set method and does not execute it
    And the change set is printed as a table
    And nothing executes until the operator types the change set name back exactly
    And afterwards only the names of the stack outputs are printed, never their values

  Scenario: The site's private chat data stack goes through the same gate
    Given a site whose site.json has an enabled chat block
    When they run the app-shell-local command with --part chat and the chat stack's name
    Then the chat stack is synthesized with papyrus-infra synth --part chat and deployed through the same change set table and typed name
    And without --part the command synthesizes the app shell as before

  Scenario: A wrong entry, an empty answer or end of input aborts
    Given the change set is printed and waiting for the operator
    When the operator types any other text, presses return with nothing, or the input ends
    Then our own unexecuted change set is deleted and the command exits non-zero

  Scenario: Removes and replaces are refused before any prompt
    Given a change set that would Remove or Replace a resource not in allowed-changes.json
    When the command reads it
    Then the change set is deleted unexecuted, the command stops and the operator is never asked to confirm

  Scenario: Anything but exactly one expected stack is refused
    Given the synthesized assembly holds no stack, two stacks, or a stack with another name
    When the command checks the manifest
    Then it stops before the CDK or any AWS call

  Scenario: A stale or modified checkout is refused
    Given the checkout is behind origin, has diverged, is ahead of origin, or has uncommitted infra, site or package files
    When the operator runs the command
    Then it stops with exit code 2 before synthesizing anything

  Scenario: The wrong AWS account stops everything
    Given the SSO profile belongs to an account other than PAPYRUS_AWS_ACCOUNT_ID or AWS_ACCOUNT_ID
    When the operator runs the command
    Then the caller identity check is the only AWS call and nothing else runs

  Scenario: The command never runs without a person at a terminal
    Given standard input is not a terminal
    When the operator runs the command
    Then it stops before any AWS call or synth, and there is no --yes, --force or other flag that skips the confirmation

  Scenario: The GitHub Actions mode is unchanged
    When the app-shell workflow runs on main
    Then it still deploys the checked assembly without a prompt, and npm run deploy in infra/amplify-app-shell refuses and points at the gated command
