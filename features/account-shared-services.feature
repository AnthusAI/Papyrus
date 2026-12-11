Feature: A deployment account gets the shared services a Papyrus site's backend needs, from its own pipeline
  From Papyrus 5.144 every site's wake queue maps to the Lambda papyrus-procedure-runner, and the runner and the site's functions use the account's
  monitoring table. Papyrus's release deploys those only in papyrus-production. Humorus, in another organisation's account, could not build 5.144
  ("Function does not exist", PPY-31e4dd). Ryan's rule: shared services run inside the deployment's own account, applied by a pipeline from Git, and
  a deployment in another organisation needs nothing from ours (PPY-1a6aa6). So the deployment repository's account pipeline deploys them, from the
  papyrus: templates of its pinned Papyrus, with roles that trust only that repository. These scenarios are checked by
  procedures/newsroom/tests/test_account_shared_services.py; nothing calls AWS.

  Scenario: The baseline gives nothing new unless the deployment asks for shared services
    Given an account baseline that does not set AllowSharedServices
    Then the service role, the deploy role and the plan role resolve to exactly the policies they had before
    And the same holds for the local baseline's service role, which stays identical to the GitHub baseline's

  Scenario: With shared services the service role may create exactly the runner, its repository and the monitoring table
    Given an account baseline with AllowSharedServices true
    Then the service role may manage the table papyrus-monitoring-MonitoringTable-<prefix>, the parameter /papyrus/monitoring/table-name, the repository, function and log group papyrus-procedure-runner and queues named <prefix>-procedure-runner-*
    And its only IAM rights are on roles named <prefix>-procedure-runner-*, with inline policies only and the role passed to Lambda alone
    And no pipeline role and no other resource matches any of those names

  Scenario: The deploy role may push only the runner image and the plan role only reads
    Given an account baseline with AllowSharedServices true
    Then the deploy role may push images to the papyrus-procedure-runner repository and nothing else of ECR, and list the AppSync APIs
    And the plan role may list the AppSync APIs and change nothing

  Scenario: An account shared with a product is refused until the runner role carries the boundary
    Given an account baseline with AllowSharedServices true and a ZoneId
    Then a template rule refuses the apply and names PPY-f09f5d

  Scenario: The runner's API ids are discovered, never written in Git
    Given an app shell stack whose CmsAppId output names the site's Amplify app
    When the deploy resolves NewsroomApiIds with appsync.amplifyBranchApis
    Then it is the one API tagged with that app and the branch
    And a site whose backend has no API yet, or two APIs, stops the deploy with the reason

  Scenario: A deployment repository deploys the three stacks from its pinned Papyrus
    Given a deployment config with the monitoring table, the runner repository and the runner, each a papyrus: template
    When its account pipeline deploys
    Then the stacks are created in that order through the deployment's own service role
    And the runner's image is built by Papyrus's own build script, run in the Papyrus checkout, with no template bucket
    And the runner receives the table's name from the table stack and the site's API id from the discovery

  Scenario: The account's monitoring table is the table the runner and the site functions already expect
    Given the monitoring table account stack
    Then its keys, index, time to live, recovery and encryption equal those of the papyrus-monitoring stack's table, and it is retained
    And its name matches the table the site functions are granted, and it writes the parameter they read

  Scenario: Papyrus's own runner keeps the same grant
    Given Papyrus's release configuration
    Then the runner receives the seven sites' API ids as one joined list from the papyrus-monitoring outputs
    And its role grants exactly the Query and Mutation fields of each of them

  Scenario: The account pipeline can build an arm64 image
    Given the reusable account-stacks workflow
    Then its deploy job sets up QEMU and buildx before it signs in and deploys
