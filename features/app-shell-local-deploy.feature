Feature: Deploy the app-shell stack from a local checkout without a typed confirmation
  The per-site app-shell CDK stack is an infrastructure change like any other: it is always shown and then executes with no prompt
  (decided by Ryan on 2026-12-12: nobody read the typed-confirmation tables; the allowed-changes.json guard stays). A person runs `python infra/pipeline/stack_deploy.py app-shell-local --site infra/site.json --stack-name NAME` from the
  site's repository. It uses the preflight and the deployer of local operator mode (features/account-pipeline-local.feature): one implementation of the
  Remove/Replace review. The GitHub Actions workflow app-shell-deploy.yml is unchanged.
  These scenarios are checked by procedures/newsroom/tests/test_app_shell_local.py.

  Scenario: The change set is shown and executes without a prompt
    Given an operator with the account SSO profile and a current checkout of the site's repository
    When they run the app-shell-local command
    Then the stack is synthesized, the CDK creates the change set with the prepare-change-set method and does not execute it
    And the change set is printed as a table
    And it then executes with no prompt
    And afterwards only the names of the stack outputs are printed, never their values

  Scenario: The site's private chat data stack goes through the same gate
    Given a site whose site.json has an enabled chat block
    When they run the app-shell-local command with --part chat and the chat stack's name
    Then the chat stack is synthesized with papyrus-infra synth --part chat and deployed through the same change set table and no prompt
    And without --part the command synthesizes the app shell as before

  Scenario: Removes and replaces are refused before executing
    Given a change set that would Remove or Replace a resource not in allowed-changes.json
    When the command reads it
    Then the change set is deleted unexecuted, the command stops and nothing is executed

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

  Scenario: The command needs no terminal
    Given standard input is not a terminal
    When the operator runs the command
    Then it goes on, and there is no prompt to answer

  Scenario: The GitHub Actions mode is unchanged
    When the app-shell workflow runs on main
    Then it still deploys the checked assembly without a prompt, and npm run deploy in infra/amplify-app-shell refuses and points at the gated command
