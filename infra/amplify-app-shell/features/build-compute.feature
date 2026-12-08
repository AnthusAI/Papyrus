Feature: A site chooses the size of the machine that builds it
  Amplify builds a site on an instance the app names: STANDARD_8GB (4 vCPU, 8 GiB), LARGE_16GB (8 vCPU, 16 GiB) or
  XLARGE_72GB (36 vCPU, 72 GiB). The site setting cms.buildComputeType chooses it, so a site whose build is slow on the
  standard instance can ask for a larger one in its config and the app-shell stack applies it. Changing it is a
  CloudFormation Modify of the Amplify app's JobConfig: no replacement. STANDARD is kept as the older name of STANDARD_8GB.
  Executable by scripts/test-build-compute.ts.

  Scenario Outline: The app shell builds on the instance the site names
    Given a site config with cms.buildComputeType "<type>"
    When the app shell template is synthesized
    Then the Amplify app's build compute type is "<type>"

    Examples:
      | type        |
      | STANDARD_8GB |
      | LARGE_16GB  |
      | XLARGE_72GB |

  Scenario: A name Amplify does not offer is refused
    Given a site config with cms.buildComputeType "HUGE"
    When the site config is validated
    Then validation fails listing the instance names Amplify offers
