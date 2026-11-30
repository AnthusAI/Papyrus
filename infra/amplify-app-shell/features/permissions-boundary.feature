Feature: Roles made by a newsroom deploy carry the permissions boundary
  An account bootstrapped with the narrowed CDK execution policy (infra/account/execution-policy.yaml, story PPY-5d24eb) allows iam:CreateRole only for
  a role that carries the policy's boundary managed policy, `<prefix>-boundary`. The Papyrus CDK apps therefore put it on every role they create in a
  dedicated newsroom: the app shell and the private chat stack from site.json `aws.permissionsBoundaryName`, and the Amplify backend from the build
  variable `PAPYRUS_PERMISSIONS_BOUNDARY_NAME`, which the app shell sets on the Amplify app from the same field. It is CDK's own permissions boundary
  aspect, so L1 roles, L2 roles, custom resource provider roles and the roles of nested stacks are all covered, with no per-role edit. The name is the
  policy's name, not its ARN: the ARN is built from the partition and account pseudo parameters, so no account id is in Git. Off by default: with no
  name set nothing is added and every template is what it was. Story PPY-61e96f.
  Executable by scripts/test-permissions-boundary.ts (infra/amplify-app-shell/lib/permissions-boundary.test.ts for the app shell, the chat stack and
  site.json; a tree with every kind of role for the backend's aspect) and scripts/permissions-boundary-backend-synth.check.ts (the whole backend synthesized).

  Scenario: Every role has the boundary
    Given the app shell, the private chat stack and the Amplify backend are synthesized with a boundary policy name
    Then every AWS::IAM::Role in the templates, in nested stacks and custom resource providers too, has PermissionsBoundary set to that policy
    And the policy's ARN is built from the partition and the account of the deployment, with no account id in the template

  Scenario: Without the parameter nothing changes
    Given no boundary policy name is set
    Then no role has a PermissionsBoundary
    And the synthesized templates are exactly what they were before the setting existed

  Scenario: A boundary name that is not a policy name is refused
    Given a boundary policy name that is empty, has a path or has a character IAM does not allow
    Then the app shell and the backend synthesis fail and say what a policy name is

  Scenario: A role without the boundary is refused
    Given the narrowed execution policy
    When a deploy creates a role with no boundary
    Then CloudFormation is denied
    And this is checked by procedures/newsroom/tests/test_execution_policy.py, which holds the template's deny statement
