Feature: images, figures, guidelines and system run on the papyrus grammar from the command line
  Pictures, figures, guidelines and the system's operator commands moved to the grammar. A command that was removed answers with its new name and the usage line
  of the new command, and runs nothing. The operator commands of the system group wrap the commands they replaced: they need AWS credentials (except a page projection of a local folder), they pass their
  flags through unchanged, and the deploy's page projection is one of them.

  Scenario: Operator commands need operator credentials
    When the person types "papyrus system pages project --all"
    Then the CLI fails with exit code 1
    And the CLI error says "papyrus system pages project is an operator command. Run it with AWS credentials: papyrus --auth iam system pages project"

  Scenario: Projecting a folder of content on this machine needs no AWS credentials
    Given the person has no AWS credentials
    When the person types "papyrus system pages project --all --from-dir content --static-dir web --out out"
    Then the command that ran is "content project" with the flags "--all --from-dir content --static-dir web --out out"

  Scenario: A local projection that reads the site bucket still needs operator credentials
    Given the person has no AWS credentials
    When the person types "papyrus system pages project --all --from-dir content --out out --bucket site-bucket"
    Then the CLI fails with exit code 1
    And the CLI error says "papyrus system pages project is an operator command. Run it with AWS credentials: papyrus --auth iam system pages project"

  Scenario: The deploy projection runs as system pages project
    Given the operator uses AWS credentials
    When the person types "papyrus system pages project --all --static-dir out --bucket site-bucket --json"
    Then the command that ran is "content project" with the flags "--all --static-dir out --bucket site-bucket --json"

  Scenario: An operator command answers --help from its usage entry and runs nothing
    Given the operator uses AWS credentials
    When the person types "papyrus system pages project --help"
    Then the CLI output starts with "Usage: papyrus system pages project"
    And no content command ran

  Scenario: The system group lists its reads and its operator commands
    When the person types "papyrus system --help"
    Then the CLI output lists "deployments status" under the stage "Inspect" tagged read
    And the CLI output lists "pages project" under the stage "Operate"
