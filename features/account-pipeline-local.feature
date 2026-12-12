Feature: Apply an account from a local checkout
  A private deployment repository with no paid GitHub Actions minutes still defines its AWS account in Git and applies it with one repeatable
  command. The operator signs in with an AWS SSO profile and runs
  `python infra/pipeline/stack_deploy.py local-apply` from a checkout of the deployment repository. The deployer is the same one the GitHub
  Actions mode uses: the same stack-state checks, the same Remove and Replace refusal, the same IMPORT rules. The only addition is a person
  who reads every change set and types its name back before it runs. The GitHub Actions mode is unchanged.
  These scenarios are checked by procedures/newsroom/tests/test_local_operator.py.

  Scenario: A change set is always shown before it runs
    Given an operator with the account SSO profile and a checkout of the deployment repo
    When they run the apply command
    Then every stack change set is created and printed as a table
    And nothing executes until the operator types the change set name back exactly

  Scenario: A wrong name, an empty answer or end of input aborts
    Given a change set is printed and waiting for the operator
    When the operator types any other text, presses return with nothing, or the input ends
    Then our own unexecuted change set is deleted, the command exits non-zero and no later stack is touched

  Scenario: Keys typed before the prompt appears do not answer it
    Given the operator pressed return or typed a word while an earlier step was still running
    When the change set is printed and the prompt appears
    Then that earlier input is discarded and only what is typed after the prompt counts
    And a wrong name, an empty answer or end of input after the prompt still cancels

  Scenario: The command never executes without a person at a terminal
    Given standard input is not a terminal
    When the operator runs the apply command
    Then it stops before any AWS call and says it needs a person at a terminal
    And there is no flag that skips the confirmation

  Scenario: Removes and replaces are refused
    Given a change set that would Remove or Replace a resource not in allowed-changes.json
    When the operator tries to execute it
    Then the change set is deleted unexecuted and the command stops
    And the operator is never asked to confirm it

  Scenario: A change set with no changes is reported and deleted
    Given a stack whose template and parameters match the live stack
    When the operator runs the apply command
    Then it says there are no changes for that stack, deletes the change set and goes on to the next stack

  Scenario: A parameter-type migration with identical resources is shown, typed and stored
    Given the live budget stack stores its alert address parameter as the name of an SSM parameter
    And the checkout's template makes it a plain String with an email pattern, and the typed address equals the live subscriber
    When the operator runs the apply command and CloudFormation creates a change set with no resource changes
    Then the change set is shown as "No resource changes; the stored template and parameters change:" with each parameter difference listed
    And the address itself is never printed
    And it executes only after the operator types the change set name back, so the new template and parameter are stored
    And any other answer deletes it unexecuted

  Scenario: A refused change set is never called nothing to deploy while the stored parameters differ
    Given the same parameter-type migration
    When CloudFormation refuses the change set because it "didn't contain changes"
    Then the command stops, executes nothing and lists the parameter differences
    And it says the stack still holds its old template and parameters
    But a refused change set that differs only in comments or descriptions is nothing to deploy, and says the stack keeps its older text

  Scenario: A stale checkout is refused
    Given the checkout is behind origin, or has diverged from it
    When the operator runs plan or apply
    Then the command stops with exit code 2 and says to pull first
    And a checkout with local infra changes that are not committed is refused too, naming the files

  Scenario: Unpushed commits are not applied
    Given the checkout is ahead of origin
    When the operator runs apply
    Then the command stops and says to push first, because the account is defined in Git
    And a read-only plan still runs

  Scenario: The wrong AWS account stops everything
    Given the SSO profile belongs to an account other than the one in PAPYRUS_AWS_ACCOUNT_ID or AWS_ACCOUNT_ID
    When the operator runs plan or apply
    Then the first AWS call is the caller identity check, the command stops and nothing else is called

  Scenario: The change set name says where it came from
    When the operator applies from a local checkout
    Then the change set name contains local, the short commit sha of the checkout and a timestamp

  Scenario: The plan runs from a developer machine
    Given an SSO profile and no GitHub environment variables
    When the operator runs the plan command
    Then it reads the account with that profile and creates nothing

  Scenario: The first build runs by hand
    Given an Amplify app with a repository and the Google client stored
    When the operator runs the first-build command
    Then both passes run, resumable and idempotent, with no scheduled watcher
    And the check command says plainly what is still missing

  Scenario: Roles trust the operator, not GitHub
    When the baseline is applied in local mode
    Then it creates no GitHub OIDC provider and no role trusted to a repository
    And it creates the two CloudFormation service roles the operator passes with --role-arn

  Scenario: A stack another deployer runs without a service role keeps running without one
    Given a stack in the config with "callerCredentials": true (a site's edge stack, which its Amplify build updates without a role)
    When the operator applies it
    Then the change set is created with no service role, so CloudFormation acts with the operator's credentials and no role is associated with the stack
    And it is shown and typed back like every other change set
    But the GitHub Actions mode refuses such a stack, --role-arn beside it is refused, and a callerCredentials that is not true or that sits beside a serviceRoleName is a config error
