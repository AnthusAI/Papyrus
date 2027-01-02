Feature: The agent runtime is packaged, described in Git and created by the release
  A site's wakes can run in an Amazon Bedrock AgentCore runtime (agentcore-host.feature). The runtime's zip is built by the release from the code in
  Git, the runtime runs as the procedure runner's role, and one switch written by the runtime's own stack says which sites run there. Nobody builds,
  uploads or switches by hand.

  Scenario: The zip is named by a hash of what it is built from
    Given the files the runtime zip is built from
    When one of those files changes
    Then the zip's name changes
    And an unchanged tree has the same zip name

  Scenario: The zip holds what the runner image holds, for the runtime's processor
    Given the runtime's build script
    Then it installs the runner image's requirements with the AgentCore adapter of Tactus
    And it installs them for the processor the runtime is declared with

  Scenario: The zip is uploaded only to the Papyrus account and only once
    Given the runtime's build script
    Then an upload from another account is refused
    And a zip that is already uploaded is not built again

  Scenario: The first upload of a new zip finds it missing, and a refused check is still a failure
    Given the pipeline's roles
    Then the role that runs the release's builds may list the asset bucket under the zips' prefix and nowhere else
    And a check that S3 refuses with 403 stops the build instead of counting as a missing zip
    And CloudFormation may read any version of the zips

  Scenario: The runtime is the runner under another roof
    Given the runtime stack template
    Then the runtime runs as the runner's role from the uploaded zip
    And the runner's role may be the runtime, read the switch and send wakes to that runtime only

  Scenario: The switch the stack writes is the switch the runner reads
    Given the runtime stack template
    Then the runner reads the runtime and the sites from the parameter the stack writes

  Scenario: The pipeline may manage that one runtime and no other
    Given the pipeline's roles
    Then CloudFormation may manage the runtime by its name and create one only with the Papyrus tag
    And every call CloudFormation's runtime handler makes on create, update and delete is allowed, and one on a runtime with no id yet only with the Papyrus tag

  Scenario: The release creates the runtime's stack and moves the one site named in Git
    Given the release configuration for the runtime
    Then the runtime stack comes after the runner stack and is fed from the runner and monitoring stacks
    And it is not on hold and names Machines on Machines alone
