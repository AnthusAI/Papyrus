@cli
Feature: Asking any command for help never runs it
  An operator who types a command followed by --help (or -h) wants to read how to use it. Most commands that change
  data write by default, so a help request that reached one would perform the write. Every command, subcommand and
  group therefore answers a help request with its usage and a success exit, before the CLI signs in, builds a backend
  client, or reads or writes anything. Groups list their commands. A word the CLI does not know is still reported as
  unsupported, with the group's usage. Nothing here touches a real site, network, keychain or file.

  Scenario: A command that writes by default only prints its usage
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus references backfill-feed-keys --help"
    Then the exit code is 0
    And the output starts with "Usage: papyrus references backfill-feed-keys"
    And nothing was touched

  Scenario: Help after other arguments is still help
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus system content list-published articles --limit 5 -h"
    Then the exit code is 0
    And the output starts with "Usage: papyrus system content list-published"
    And nothing was touched

  Scenario: An operator command with a flag it does not take answers with its usage line and runs nothing
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus pods load ./notes --bogus"
    Then the exit code is 2
    And the error says "Unknown flag '--bogus'." and shows the usage line "papyrus pods load <pod> [--dry-run] [--tenant VALUE]"
    And nothing was touched

  Scenario: A knowledge command with a flag it does not take or a flag it needs missing answers with its usage line and runs nothing
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus knowledge concepts rename --key person--ada --name Ada --actor ai --bogus"
    Then the exit code is 2
    And the error says "Unknown flag '--bogus'." and shows the usage line "papyrus knowledge concepts rename --key VALUE --name VALUE --actor VALUE [--actor-name VALUE] [--amplify-outputs VALUE] [--dry-run]"
    And nothing was touched
    When the operator runs "papyrus knowledge concepts rename --key person--ada --actor ai"
    Then the exit code is 2
    And the error says "Missing --name." and shows the usage line "papyrus knowledge concepts rename --key VALUE --name VALUE --actor VALUE [--actor-name VALUE] [--amplify-outputs VALUE] [--dry-run]"
    And nothing was touched

  Scenario: A stories, readers, procedures, guidelines or reviews command with a wrong flag or a missing one answers with its usage line and runs nothing
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus stories repair-versions --story story-1 --bogus"
    Then the exit code is 2
    And the error says "Unknown flag '--bogus'." and shows the usage line "papyrus stories repair-versions --story VALUE [--dry-run]"
    And nothing was touched
    When the operator runs "papyrus readers pin-proposal --json"
    Then the exit code is 2
    And the error says "Missing <proposal-id>." and shows the usage line "papyrus readers pin-proposal <proposal-id> [--json]"
    And nothing was touched
    When the operator runs "papyrus procedures set-rung --id rating --rung propose"
    Then the exit code is 2
    And the error says "Missing --reason." and shows the usage line "papyrus procedures set-rung --id VALUE --rung VALUE --reason VALUE [--dir VALUE] [--core VALUE] [--on-instruction-of VALUE] [--quote VALUE] [--agent VALUE] [--apply] [--scope VALUE]"
    And nothing was touched
    When the operator runs "papyrus reviews list-submissions --kind form_submission --status maybe"
    Then the exit code is 2
    And the error says "--status must be one of open, handled, all." and shows the usage line "papyrus reviews list-submissions --kind VALUE [--form VALUE] [--json] [--limit N] [--status open|handled|all]"
    And nothing was touched
    When the operator runs "papyrus guidelines check-unchecked-drafts --limit many"
    Then the exit code is 2
    And nothing was touched

  Scenario: A references command that writes by default refuses a missing required flag and runs nothing
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus references make-catalog --input sources.txt"
    Then the exit code is 2
    And the error says "Missing --output." and shows the usage line "papyrus references make-catalog --input VALUE --output VALUE"
    And nothing was touched

  Scenario: A references command that writes by default refuses a flag it does not take and runs nothing
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus references backfill-feed-keys --corpus-key a --bogus"
    Then the exit code is 2
    And the error says "Unknown flag '--bogus'." and shows the usage line "papyrus references backfill-feed-keys [--site VALUE] [--corpus-key VALUE] [--all-corpora] [--positive-label VALUE] [--dry-run]"
    And nothing was touched

  Scenario: A nested group lists its commands
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus system pages --help"
    Then the exit code is 0
    And the output lists the commands "rerender", "project" and "update-live"
    And nothing was touched

  Scenario: Every route the CLI knows answers help without being run
    Given a world where touching a backend client, the network or a file fails the test
    When the operator asks every route for "--help"
    Then every route exits 0 and prints usage
    And nothing was touched

  Scenario: An unknown command is still reported, with the group's usage
    Given a world where touching a backend client, the network or a file fails the test
    When the operator runs "papyrus procedures no-such-command --help"
    Then the exit code is not 0
    And the error says the command is unknown and lists the group's commands
    And nothing was touched
