Feature: A site's Amplify build can run with a scoped role instead of account administrator
  Every site's production build has run as the AWS-managed AdministratorAccess policy, so one bad merge, a bad install script or a buggy
  deploy command could rewrite the pipeline's own roles or touch another site's data. The site setting cms.buildRole chooses what the
  build runs as: administrator (the default, so nothing changes until a site opts in) or scoped, which is AWS's AmplifyBackendDeployFullAccess,
  the grants this site's build commands use, and an explicit deny on the pipeline's own roles and stacks. A site moves to scoped one at a time,
  starting with Machines on Machines, and moves back by changing one value. Scoping does not narrow the account's CDK bootstrap execution role,
  which still decides what a deployed template may create.
  Executable by scripts/test-infra-build-role.ts.

  Scenario: A site that does not set cms.buildRole keeps the administrator build role
    Given a site config that does not set cms.buildRole
    When the app shell template is synthesized
    Then the build role carries AdministratorAccess and says so in its description
    And no scoped grants policy is created

  Scenario: A scoped build role carries no administrator policy anywhere
    Given a site config with cms.buildRole "scoped"
    When the app shell template is synthesized
    Then the build role carries AmplifyBackendDeployFullAccess by its service-role path, the only ARN IAM attaches
    And no template resource names AdministratorAccess, PowerUserAccess or IAMFullAccess

  Scenario: The scoped role is granted what this site's build commands use
    Given a site config with cms.buildRole "scoped"
    When the app shell template is synthesized
    Then the build role may read this site's parameters under /papyrus/<site>/
    And it may reach this site's wake queue, schedule group and scheduler role, passing the role only to the scheduler
    And it may sign this site's authoring requests and read and write its media and preview files
    And none of its allowed statements grants a wildcard over IAM or STS

  Scenario: The scoped role covers every AWS call of the agents, schedules, listeners and Alexa steps
    Given a site config with cms.buildRole "scoped"
    When the app shell template is synthesized
    Then the build role may read the monitoring table's name parameter and read the monitoring stack's table with GetItem and Query only, which `python -m papyrus.site_build sync-schedules` does to find each agent's router publication
    And it may read the site's list settings and read and write the site's listener index, as objects in this site's media bucket under tenants/<tenant>/site/lists/ and tenants/<tenant>/site/listeners/, which the schedules and listeners steps do
    And it may read and write the one parameter /papyrus/sites/<site>/runtime of this site, where `sync-schedules` records where the site is for the shared procedure runner
    And it may read the shared Alexa developer credentials by name, write this site's own /papyrus/<site>/alexa/ parameters, change the invoke permission of this app's Alexa skill function and read the account-linking client of a user pool, which `papyrus-app alexa-sync` does
    And no grant for these steps is on IAM, STS, KMS or CloudFormation, and none names another site's parameters, queue or schedule group

  Scenario: The scoped role lets Amplify write the site's server logs
    Given a site config with cms.buildRole "scoped"
    When the app shell template is synthesized
    Then the build role may create and write only the site's own /aws/amplify/<app id> log group and its streams

  Scenario: The scoped role can never change the pipeline's own roles or stacks
    Given a site config with cms.buildRole "scoped"
    When the app shell template is synthesized
    Then the build role is denied every IAM action and assuming roles named papyrus-pipeline-, papyrus-stack- and papyrus-shared-
    And it is denied every CloudFormation action on the papyrus-stack-pipeline and papyrus-pipeline-approver stacks

  Scenario: A value other than administrator or scoped is refused
    Given a site config with cms.buildRole "admin"
    When the site config is validated
    Then validation fails naming cms.buildRole and the two allowed values

  Scenario: Choosing scoped changes only the build role and its grants
    Given the same site config with and without cms.buildRole "scoped"
    When both templates are synthesized
    Then every resource other than the build role and its grants policy is the same
