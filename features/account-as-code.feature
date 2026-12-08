Feature: A customer's account is one checked-in definition, and a re-run changes nothing
  Ryan (2026-12-01): "We cannot expect any customer to manually do all this setup. It needs to be encoded and repeatable." A deployment repository holds
  `infra/account.yaml`: the execution policies and boundary, the account roles, the CDK bootstrap with its parameters, the budget, CloudTrail, SES,
  and the order between them (epic PPY-0758a1, story PPY-29a172, plan docs/plans/account-operator-experience.md). `papyrus system account plan` and `apply`
  read the live account against it and report "no changes" or the drift. They use read calls only (describe, get-template and the discovery lists):
  no change set is created and nothing is asked. `papyrus system account write-stacks-file` writes the deployer's config, `infra/stacks.json`, from the same
  definition, so nobody edits that file. Values are written in the definition, derived from another stack's output, discovered from the account by
  code that only reads, or secrets the stack keeps. These scenarios are checked by procedures/newsroom/tests/test_account_definition.py, with a fake
  cloud that has only the read methods and holds the stacks the DataParade M1 apply created.

  Scenario: The definition reproduces M1
    Given DataParade's infra/account.yaml
    Then each stack renders the template and parameters the M1 runbook applied, with the discovered values read from a fake account
    And the CDK bootstrap's qualifier, execution policy ARNs and FileAssetsBucketKmsKeyId=AWS_MANAGED_KEY are written in the definition, not inherited

  Scenario: A re-run on the set-up account reports no changes
    Given the stacks M1 created
    When the operator runs papyrus system account plan or apply
    Then every stack is reported as no changes, no change set is created, nothing is asked, and the exit code is 0
    And the report holds no account id, zone id, distribution id or pool id

  Scenario: Drift is named
    Given a changed record pattern, a different pinned CDK version, or a product distribution the policy does not name
    Then the stack, the field and the kind of drift (parameter, template or discovery) are reported
    And plan exits 0, and plan --check exits 4

  Scenario: Discovery drift is reported, not hidden
    Given a product distribution created after the execution policy was applied
    Then the execution policy stack is reported as discovery drift for ProductDistributionIds, with counts and no id
    And a distribution the newsroom's own stacks created is never counted as the product's

  Scenario: A hand-made CDK bootstrap is compared, never replaced
    Given a CDKToolkit made outside the engine, from the CDK's own template
    Then equal parameters, defaulted ones included, mean no changes
    And a difference is drift that needs an approved change set, and plan creates none

  Scenario: A stack that is missing or in a failed state is a pending change, not a crash
    Given a stack of the definition that does not exist, or is in ROLLBACK_COMPLETE
    Then plan says it is pending or blocked and goes on to the next stack

  Scenario: The definition holds no secret, email or account id
    When the definition is validated
    Then a value shaped like an email, a 12-digit id, an ARN or a key is refused, and the message never repeats the value
    And an unknown key is an error

  Scenario: Order is declared
    Then needs decides the stages, an output a stack reads must come from a stack it needs, and a cycle is an error

  Scenario: The deployer's config is generated
    When the operator runs papyrus system account write-stacks-file
    Then infra/stacks.json holds the stacks the CloudFormation service role applies, with discovered values as {"fromDiscovery": ...} and the kept secret as an environment variable with keepPrevious
    And render --check exits 4 when the file is stale

  Scenario: An expired sign-in stops the command
    Given the AWS SSO session has expired
    When the operator runs papyrus system account plan
    Then it prints the login command, changes nothing and exits 3
    And a profile signed in to a different account than the one it is configured for is refused before any stack is read
