Feature: Private site builds verify the LeftBlock CI receipt before deploying
  Amplify builds only deploy. A private repository gets no GitHub Actions minutes and no branch protection, so
  its tests run locally and `leftblock ci` posts a `leftblock/ci` commit status for the exact commit it tested.
  A site that opts in with `ci.gate: leftblock-receipt` makes the first commands of its production build read
  that status for $AWS_COMMIT_ID from GitHub, so a commit without a successful receipt stops in well under a
  minute, before `npm ci`, instead of failing a twelve minute build. A site without `ci` is not changed at all.
  By default ("ci.receipt": "github-status") the GitHub token is a SecureString at /papyrus/<siteId>/github-status-token
  created by the app-shell stack. A site that sets "ci.receipt": "aws-ssm" holds no long-lived key at all: `leftblock ci`
  writes each receipt as an SSM String parameter /papyrus/<siteId>/ci-receipts/<sha> with the operator's short-lived
  credentials, and the build reads it with its own role.
  Executable by scripts/test-infra-ci-gate.ts.

  Scenario: a site without a ci section keeps today's build spec and synthesizes nothing new
    Given a site config without a "ci" section
    When the app shell stack is synthesized
    Then no build spec contains the receipt gate
    And no github-status-token parameter or read grant exists

  Scenario: private site build without a receipt stops before npm ci
    Given a private site config with ci gate "leftblock-receipt"
    And GitHub reports no "leftblock/ci" status for the build's commit
    When the generated gate commands run
    Then the build exits with status 1
    And it prints "No LeftBlock CI receipt for" the commit id with the instruction to run `leftblock ci` and push again
    And the gate is the first backend command, ahead of "npm ci"

  Scenario: a failure receipt, an unreadable response and a missing commit id also stop the build
    Given a private site config with ci gate "leftblock-receipt"
    When the status is "failure", or GitHub cannot be read, or AWS_COMMIT_ID is empty
    Then the build exits with status 1

  Scenario: private site build with a success receipt deploys
    Given a private site config with ci gate "leftblock-receipt"
    And GitHub reports a "success" "leftblock/ci" status for the build's commit
    When the generated gate commands run
    Then the gate passes and the build continues to "npm ci"
    And this holds with jq and with the grep and awk fallback

  Scenario: the stack grants the build role one parameter and nothing else
    Given a private site config with ci gate "leftblock-receipt"
    When the app shell stack is synthesized
    Then one SecureString parameter "/papyrus/<siteId>/github-status-token" is created by the stack
    And the build service role may only ssm:GetParameter that parameter for the gate
    And the reader app of the same site shares the same parameter

  Scenario: the gate must match how the site deploys
    Given a site config
    When autoDeploy is true and the gate is "leftblock-receipt", or autoDeploy is false and the gate is "actions"
    Then the config is rejected
    And requireSignature true is rejected until signature verification exists

  Scenario: an aws-ssm site gets the receipt read grant and no token parameter
    Given a private site config with ci gate "leftblock-receipt" and ci receipt "aws-ssm"
    When the app shell stack is synthesized
    Then no github-status-token parameter exists and no SecureString parameter or its provider is created for the gate
    And the build service role may only ssm:GetParameter "/papyrus/<siteId>/ci-receipts/*" in its own partition, region and account
    And the reader app of the same site shares that grant
    And no build spec calls GitHub

  Scenario: an aws-ssm build spec reads the SSM receipt and checks the result and the sha before npm ci
    Given a private site config with ci gate "leftblock-receipt" and ci receipt "aws-ssm"
    When the generated gate commands run with the receipt of the build's commit
    Then the gate reads "/papyrus/<siteId>/ci-receipts/$AWS_COMMIT_ID" and is the first backend command, ahead of "npm ci"
    And it passes only when the receipt's result is "success" and its sha equals the build's commit id
    And a failure result, a receipt for another sha, a missing parameter, an empty or unparsable value and an empty AWS_COMMIT_ID exit with status 1
    And each failure prints "No LeftBlock CI receipt for" the commit id with the instruction to run `leftblock ci` and push again

  Scenario: github-status remains the default
    Given a private site config with ci gate "leftblock-receipt" and no ci receipt
    When the app shell stack is synthesized
    Then the github-status-token parameter, its read grant and the GitHub gate are created exactly as before
    And naming ci receipt "github-status" gives the identical build spec and template

  Scenario: an invalid receipt value or combination is rejected
    Given a site config
    When ci receipt is neither "github-status" nor "aws-ssm", or is set while ci gate is "actions", or ci statusContext is set with ci receipt "aws-ssm"
    Then the config is rejected with an error naming the key
