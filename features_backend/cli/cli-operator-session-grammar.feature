Feature: Sign-in, pods, system analysis, accounts and the design system run on the papyrus grammar
  The sign-in commands stay top-level words, and they run before the checkout guard and any site check, so a person can sign in to a new site from anywhere. Pods are the
  pods group. Analysis, Cyclotron examples, the AWS account definition and a site repository's Google secrets are system commands. The design system is read, downloaded
  and published under figures. A removed word answers with the new one and runs nothing.

  Scenario Outline: A removed word points to its new name
    When the person types "<line>"
    Then the CLI fails with exit code 2
    And the CLI error says "<message>"

    Examples:
      | line                                         | message                                                                                                         |
      | papyrus design-system push ./ds --reason x   | 'design-system push' is now 'figures publish-design-system'.                                                  |
      | papyrus pod check ./notes                    | 'pod check' is now 'pods check'.                                                                                 |
      | papyrus pod init ./notes                     | 'pod init' is now 'pods create'.                                                                                 |
      | papyrus analysis run-now --profile p         | 'analysis run-now' is now 'system analysis run-profile'.                                                        |
      | papyrus account up                           | 'account up' is now 'system account apply'.                                                                      |
      | papyrus site google-secrets set              | 'site google-secrets' is now 'system site set-google-secrets' or 'system site check-google-secrets'.           |
      | papyrus auth status                          | 'auth' is gone: papyrus whoami --no-renew shows each signed-in session without renewing it.                    |

  Scenario: The analysis tests command points to the npm scripts
    When the person types "papyrus analysis test category-mappers"
    Then the CLI fails with exit code 2
    And the CLI error says "'analysis test' was removed: it only ran unit tests. Run npm run test:categories or npm run test:identifier-backfill."

  Scenario: Sign-in commands stay top-level and run ahead of the checkout guard and the site check
    Given the checkout guard would refuse every command
    And the environment names the site "ghost.example", which the person has not signed in to
    And the CLI records the functions that commands wrap
    When the person types "papyrus login new.example"
    Then the CLI succeeds with exit code 0
    And the function of "login" received the words "new.example"

  Scenario: Every session word is a top-level command
    Given the CLI records the functions that commands wrap
    When the person types "papyrus whoami --no-renew"
    And the person types "papyrus logout --all"
    And the person types "papyrus doctor --offline"
    And the person types "papyrus links --story story-1"
    Then the function of "whoami" received the words "--no-renew"
    And the function of "logout" received the words "--all"
    And the function of "doctor" received the words "--offline"
    And the function of "links" received the words "--story story-1"

  Scenario: whoami with --no-renew shows the session without renewing it
    Given the person has signed in to "alpha.example" only
    And renewing a session is an error
    When the person types "papyrus whoami --no-renew"
    Then the CLI succeeds with exit code 0
    And the CLI output has the line "{"signed_in": true}"

  Scenario: A pods command answers --help from its usage and runs nothing
    Given the CLI records the functions that commands wrap
    When the person types "papyrus pods check --help"
    Then the CLI output starts with "Usage: papyrus pods check POD"
    And no wrapped function ran

  Scenario: A site-writing analysis command needs the operator lane
    Given the CLI records the functions that commands wrap
    When the person types "papyrus system analysis run-profile --profile p"
    Then the CLI fails with exit code 1
    And the CLI error says "papyrus system analysis run-profile is an operator command. Run it with AWS credentials: papyrus --auth iam system analysis run-profile"
    And no wrapped function ran

  Scenario: Reading the analysis profiles needs no operator lane
    Given the CLI records the functions that commands wrap
    When the person types "papyrus system analysis list-profiles --json"
    Then the CLI succeeds with exit code 0
    And the function of "system analysis list-profiles" received the words "--json"

  Scenario: The Google secrets commands keep their own --site
    Given the CLI records the functions that commands wrap
    When the person types "papyrus system site check-google-secrets --site infra/site.json"
    Then the CLI succeeds with exit code 0
    And the function of "system site check-google-secrets" received the words "--site infra/site.json"

  Scenario: A command that uses no Papyrus site is not refused for a site the environment names
    Given the environment names the site "ghost.example", which the person has not signed in to
    And the CLI records the functions that commands wrap
    When the person types "papyrus system site check-google-secrets --site infra/site.json"
    Then the CLI succeeds with exit code 0
    And the function of "system site check-google-secrets" received the words "--site infra/site.json"

  Scenario: An agent reads the design system through the papyrus tool
    Given a site that stores a design system at version 2
    When the agent runs "figures show-design-system" on the papyrus tool
    Then the tool answers with the design system at version 2
    And the command line prints the same design system as lines
