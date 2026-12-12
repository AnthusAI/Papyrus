Feature: A database, bucket, user pool, DNS zone, key or API is never removed or replaced by the pipeline
  While the typed change-set confirmation is gone and agents merge with the admin bypass, the deployer keeps two hard stops. This is the first: a Remove or
  Replace of a DynamoDB table, S3 bucket, Cognito user pool, Route 53 hosted zone, KMS key or AppSync API is refused with a plain message even when
  infra/pipeline/allowed-changes.json lists it, because those hold data or identity that Git cannot rebuild. The refusal is in the review every deploy path
  runs (stack_deploy.py) and again in the local operator just before a change set executes (local_operator.py). A person who must do it does it by hand.

  Scenario: A listed Remove of a protected resource is still refused
    Given allowed-changes.json lists a Remove of the resource "Precious" in the stack "papyrus-monitoring"
    When a change set would Remove "Precious", an AWS::S3::Bucket
    Then the review refuses it and says allowed-changes.json cannot allow it

  Scenario: A Replace of any protected type is refused
    When a change set would Replace a resource of each protected type
    Then the review refuses every one, whatever allowed-changes.json lists

  Scenario: The local run stops before anything executes or is recorded
    When the local operator is asked to execute a change set that would Remove an AWS::DynamoDB::Table
    Then it is refused with the plain message
    And the run log has no line for it

  Scenario: A listed Remove of an ordinary resource still goes ahead
    Given allowed-changes.json lists a Remove of the resource "Gone" in the stack "papyrus-monitoring"
    When a change set would Remove "Gone", an AWS::SQS::Queue
    Then the review has no violation
