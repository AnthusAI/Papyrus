Feature: An account baseline for a deployment account shared with a product
  The DataParade newsroom runs in DataParade's main AWS account, which also runs the product: its Route 53 zone, CloudFront distributions and SES
  identity. The baseline's CloudFormation service role must not be able to change any of them. A deployment that owns its account (Humorus) keeps
  exactly the permissions it has today. These scenarios are checked by procedures/newsroom/tests/test_account_baseline_shared.py, which reads both
  baseline templates and resolves their conditions; nothing calls AWS.

  Scenario: A hyphenated prefix is accepted and an over-long one is refused
    Given the prefix dataparade-news
    Then both baselines accept it, and still accept humorus
    And a prefix of 41 or more characters, a leading or trailing hyphen, a double hyphen, upper case or a one-character prefix is refused
    And the longest accepted prefix still makes <Prefix>-cloudformation-roles a valid IAM role name of 64 characters or fewer

  Scenario: With a zone id the service role can write only that zone and only the named records
    Given ZoneId is a hosted zone id and RecordNamePatterns lists the newsroom's record names
    Then every Route 53 action that takes a resource is allowed only on that zone's ARN
    And ChangeResourceRecordSets is conditioned with ForAllValues:StringLike on the normalized record names, matching RecordNamePatterns
    And CreateHostedZone and UpdateHostedZoneComment are not granted
    And ListHostedZones, ListHostedZonesByName and GetChange, which IAM cannot scope, stay read-only on every zone

  Scenario: A Humorus-style deployment keeps exactly what it has today
    Given a deployment that sets none of the new parameters
    Then the service role's resolved statements are identical to the ones committed before this change
    And the role's resolved policy document is the same document, so only the template text changes (the live change set is the one to read before applying)

  Scenario: The placeholder site's CloudFront rights are optional
    Given AllowPlaceholderSite is false
    Then the service role has no CloudFront action at all
    And with the default the CloudFront statement is unchanged

  Scenario: SES identities and budgets are limited in a shared account
    Given SesIdentityDomains is a domain and a ZoneId is set
    Then the SES identity rights apply only to that domain's identity and budgets only to <Prefix>-*
    And certificates stay on every certificate because IAM cannot limit ACM by name, and the documentation says so

  Scenario: The two baselines still create the same service roles
    Then the service role resource of baseline.yaml and of baseline-local.yaml are identical
    And both templates pass cfn-lint
