Feature: A newsroom deploy cannot change what is not Papyrus
  Ryan's decision (2026-11-30): an account that also runs a product is bootstrapped with a narrowed CDK execution policy, never administrator.
  infra/account/execution-policy.yaml creates the managed policies (allow-list, explicit deny, permissions boundary); `cdk bootstrap` then names
  them in --cloudformation-execution-policies. The inventory infra/account/execution-policy-coverage.json is generated from the synthesized
  reference newsroom by infra/account/execution_policy_coverage.py, and the release test keeps the template and the inventory in step.
  These scenarios are checked by procedures/newsroom/tests/test_execution_policy.py and, for the template, by cfn-lint in CI. The scenarios
  that need a real account (a denied deploy, a normal deploy) are checked by the person who applies the policy, with a read of the change set.

  Scenario: A deploy that tries to change a non-Papyrus resource is refused
    Given the account is bootstrapped with the narrowed execution policy
    When a deploy tries to modify or delete a table, bucket, function or distribution that is not a Papyrus newsroom resource
    Then CloudFormation is denied and the stack rolls back
    And the product resource is unchanged
    And the template carries an explicit deny, which no allow can override, on the product's name prefixes
    And the newsroom prefix is never a bare product prefix

  Scenario: A normal newsroom deploy succeeds
    Given the narrowed policy
    When the app shell and the Amplify backend deploy
    Then every resource is created or updated without a permission error
    And every resource type of the synthesized reference newsroom has an allow statement for its service

  Scenario: A new service is caught before release
    Given a Papyrus change adds a resource type the policy does not allow
    When the release test synthesizes the reference newsroom
    Then the test fails and names the missing type
    And editing the template without bumping PolicyVersion also fails the test

  Scenario: An old policy blocks a newer pin
    Given the deployed policy version is older than the Papyrus pin requires
    When a build starts
    Then it stops with a message to apply the new policy first

  Scenario: The policy cannot be used to escape its own limits
    Given the narrowed policy
    Then IAM roles can be created only with the permissions boundary and only under the prefix or an Amplify name
    And no statement allows IAM on every resource
    And Route 53 changes are limited to the named zone and the listed record names
    And RDS, EC2, ECR, VPC and Route 53 zone administration are not granted
    And no account id is written in the template

  Scenario: A dedicated newsroom's own roles can do what they are built to do
    Given the reference newsroom is synthesized as a dedicated site, so the app shell and the backend roles carry the permissions boundary
    And the backend is synthesized with a distribution it creates, its certificate and its alias records in the site's zone
    When every action that any of those roles' policies allows, and every action of the AWS managed policies they carry, is read
    Then the boundary allows each of those actions, so none is denied at run time
    And the list holds what the first deploy of a dedicated newsroom needed: assuming the CDK bootstrap roles, CloudFormation, certificates, records in the zone, vector indexes, branch updates and deleting parameters
    And a statement or action removed from the boundary makes the release test fail and name the action

  Scenario: What the boundary adds is scoped to the newsroom
    Given the boundary allows role actions beyond the runtime services
    Then assuming a role is allowed only for the account's CDK bootstrap roles
    And CloudFormation writes are allowed only on the newsroom's stacks, and other stacks can only be read
    And Route 53 changes are allowed only on the one zone and the status of a change, and never zone administration
    And the key-value stores are the account's, and vector indexes are the account's and never created or deleted by a role
    And the explicit deny of the product's names, and no IAM, EC2, RDS or ECR, are unchanged

  Scenario: The boundary fits the size IAM allows
    Given IAM caps a managed policy at 6144 characters
    When the boundary is resolved with 12 product name patterns of 260 characters in all and the longest prefix, brand id and app id
    Then it is within the limit, and the product's names in every service are denied by one statement

  Scenario: IAM accepts every resource in every policy
    Given every policy and role policy template under infra/account
    When their resources are resolved with a deployment's real parameter values
    Then every Resource and NotResource is "*" or an ARN with a literal partition and a literal service
    And no resource name pattern is written as a wildcard service such as arn:*:*:*:*:*name
    And each managed policy stays within 6144 characters for 12 product name patterns of 30 characters

  Scenario: A policy update never replaces a named policy
    Given every managed policy in the execution policy has a fixed name
    When a new PolicyVersion changes their statements
    Then no policy's Description changes, because CloudFormation would replace the policy and the fixed name makes that fail

  Scenario: CloudFormation can read the CDK bootstrap version, and nothing else of the bootstrap
    Given a CDK stack such as the app shell, whose template checks the bootstrap version from /cdk-bootstrap/<qualifier>/version
    When the cfn-exec role creates its change set under the narrowed execution policy
    Then the policy allows ssm:GetParameters on parameter/cdk-bootstrap/*/version only
    And no other SSM action is allowed on any bootstrap parameter

  Scenario: Amplify can find the zone of the newsroom's domain, and writes stay in the one zone
    Given the app shell's Amplify domain, which looks up the zone with route53:ListHostedZones when it is created
    When the cfn-exec role creates the domain under the narrowed execution policy
    Then the policy allows route53:ListHostedZones and route53:ListHostedZonesByName on every zone
    And every Route 53 write, and every read of a record set or zone, outside the one zone is still denied

  Scenario: CloudFormation can read the CDK assets of a stack, and nothing else in the bootstrap bucket is granted
    Given a CDK stack such as the app shell, whose Lambda code is a zip CDK uploads to the bootstrap assets bucket
    When the cfn-exec role creates the function under the narrowed execution policy
    Then the policy allows s3:GetObject on the objects of cdk-*-assets-<account>-* only
    And no other S3 action is allowed on the bootstrap buckets

  Scenario: CloudFormation can pass its own execution role to the nested stacks it creates
    Given a CDK app whose root stack creates nested stacks, such as the Amplify backend's auth, data and storage stacks
    When the cfn-exec role creates an AWS::CloudFormation::Stack under the narrowed execution policy
    Then the policy allows iam:PassRole on the CDK CloudFormation execution role of this account and region, and only for cloudformation.amazonaws.com
    And no other bootstrap role, and no execution role of another account or region, can be passed

  Scenario: CloudFormation can hand the newsroom's roles to every service that a newsroom resource gives a role
    Given the Amplify backend's auth stack, whose admin, editor and curator groups and identity pool role attachment each name a newsroom role
    When the cfn-exec role creates them under the narrowed execution policy
    Then the policy allows iam:PassRole on the newsroom's roles to cognito-idp.amazonaws.com and cognito-identity.amazonaws.com
    And every resource type of the synthesized newsroom that takes a role has its service in the condition, so a pass to a service not listed is refused

  Scenario: CloudFormation can give the newsroom's Cognito group roles to the user pool, which names no service when it checks the pass
    Given the auth stack's admin, editor and curator groups, whose roles are named amplify-<app>-...GroupRole-...
    When the cfn-exec role creates the groups and Cognito checks iam:PassRole without iam:PassedToService
    Then the policy allows the pass of those group roles, and of no other newsroom role, when the key is absent or is a Cognito service
    And a pass of a group role to any other service is still refused

  Scenario: Names that CDK and Amplify generate without a newsroom stem can be created
    Given a dedicated newsroom's backend, whose BucketDeployment layers, Amplify table waiter state machine, Amplify Data model roles and unnamed log groups are named by CDK, Amplify or CloudFormation
    When the cfn-exec role creates them under the narrowed execution policy
    Then the policy allows layer *AwsCliLayer*, stateMachine AmplifyTableWaiterStateMachine*, role *-NONE and log-group amplify-<app>-*
    And the model roles are still created only with the permissions boundary and passed only to a listed service

  Scenario: A newsroom's event source mapping can be created with its tags
    Given the reference word stream's mapping, which CloudFormation creates with the Amplify backend's tags
    When the cfn-exec role creates it under the narrowed execution policy
    Then tagging, untagging and listing the tags of a mapping is allowed when the request or the mapping carries the newsroom's amplify:app-id tag
    And creating, changing and deleting a mapping is still allowed only for the newsroom's functions

  Scenario: The reference newsroom's synths run in parallel and a failure names its synth
    Given the inventory check synthesizes the app shell for every example site and the backend passes
    When it runs, with a worker count of half the cores up to 16 or the one in PAPYRUS_POLICY_SYNTH_WORKERS
    Then each synth writes its own output directory, so they do not collide
    And the inventory is the same as when they ran one after another
    And when a synth fails the run fails and names it, with the end of its output, after the others finished
