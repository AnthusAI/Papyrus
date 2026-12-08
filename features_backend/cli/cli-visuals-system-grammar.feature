Feature: images, figures, guidelines and system run on the papyrus grammar from the command line
  Pictures, figures, guidelines and the system's operator commands moved to the grammar. A command that was removed answers with its new name and the usage line
  of the new command, and runs nothing. The operator commands of the system group wrap the commands they replaced: they need AWS credentials (except a page projection of a local folder), they pass their
  flags through unchanged, and the deploy's page projection is one of them.

  Scenario: A former images command points to its new name
    When the person types "papyrus images capabilities"
    Then the CLI fails with exit code 2
    And the CLI error says "'images capabilities' is now 'images show-capabilities'."
    And the CLI error shows the usage line "papyrus images show-capabilities"

  Scenario: A former image style command points to the guidelines
    When the person types "papyrus images profile get"
    Then the CLI error says "'images profile get' is now 'guidelines show'."

  Scenario: An image command that was described but never built says so
    When the person types "papyrus images retry candidate-1"
    Then the CLI error says "'images retry' is not built yet."

  Scenario: A former ops command points to its system name
    When the person types "papyrus ops content project --all"
    Then the CLI fails with exit code 2
    And the CLI error says "'ops content project' is now 'system pages project'."

  Scenario: The publish commands of ops point to the stories group
    When the person types "papyrus ops content publish --id story-v3"
    Then the CLI error says "'ops content publish' is now 'stories publish'."

  Scenario: Every former editorial command points to the guidelines group
    When the person types "papyrus editorial languages"
    Then the CLI error says "'editorial languages' is now 'guidelines list-languages' or 'guidelines set-languages'."
    When the person types "papyrus editorial pack"
    Then the CLI error says "'editorial pack' is now 'guidelines show-policy-pack'."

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
