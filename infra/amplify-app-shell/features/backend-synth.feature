Feature: A site finds out in CI that its backend cannot be synthesized
  A site's Amplify build deploys its backend with papyrus-infra backend-deploy, and a backend that cannot be synthesized used to be found only
  there, minutes into the build. papyrus-infra backend-synth runs the same synthesis in a site's own CI: it loads the site's amplify/backend.ts the
  way ampx pipeline-deploy does, with the environment the Amplify build gives it, once for the release and once with every cost tag wave. It
  needs no AWS credentials and deploys nothing. Any error fails the command, so a pull request that breaks the backend fails its check
  and never reaches a build. Executable by scripts/test-backend-synth.mjs.

  Scenario: Both deploy passes are synthesized
    Given a site whose backend synthesizes
    When its CI runs papyrus-infra backend-synth
    Then the backend is synthesized for the release alone
    And the backend is synthesized again with every cost tag wave
    And nothing is deployed

  Scenario: A pass that cannot be synthesized fails the command
    Given a site whose backend fails to synthesize with every cost tag wave
    When its CI runs papyrus-infra backend-synth
    Then the command fails and names the cost tag wave that failed

  Scenario: A construct written into the outputs fails the synthesis
    Given a site whose backend writes a CDK construct into its Amplify outputs
    When its CI runs papyrus-infra backend-synth
    Then the synthesis fails with "Converting circular structure to JSON"

  Scenario: The backend sees the environment the Amplify build would give it
    Given a site whose infra/site.json turns on the MCP server
    When its CI runs papyrus-infra backend-synth
    Then the backend is synthesized with the variables the app shell puts on the Amplify branch
    And a value CloudFormation would assign is a placeholder of the right shape

  Scenario: A variable already set in the environment wins
    Given a site whose infra/site.json sets a variable the caller also sets
    When its CI runs papyrus-infra backend-synth
    Then the backend is synthesized with the caller's value
