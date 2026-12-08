Feature: The references, knowledge and editorial operator commands run on the papyrus grammar
  Every command of the references and knowledge groups that the old dispatch served, and every command of the old editorial group, is now a verb of the grammar.
  Two of them are typed editorial verbs that the hosted tools offer too: references link-reference and guidelines show-editorial-context. The rest are command-line
  commands that hand the words after them, unchanged, to the function they always ran: an editor runs the ones that work on a signed-in session, and the others need
  AWS credentials. An old name is never run: the answer says its new name. Nothing here reaches a real site, login or AWS.

  Scenario: A renamed command answers with its new words and runs nothing
    When the person types "papyrus references duplicates"
    Then the CLI fails with exit code 2
    And the CLI error says "'references duplicates' is now 'references list-duplicates'."
    When the person types "papyrus knowledge cloud-run --stage export"
    Then the CLI error says "'knowledge cloud-run' is now 'knowledge runs run-cloud-stage'."
    When the person types "papyrus editorial pack"
    Then the CLI error says "'editorial pack' is now 'guidelines show-policy-pack'."
    When the person types "papyrus editorial"
    Then the CLI error says "'editorial' is gone. Its commands moved to papyrus guidelines"
    When the person types "papyrus references request-delegation"
    Then the CLI error says "'references request-delegation' was retired with the delegated curation relay."

  Scenario: An operator command hands its words, unchanged, to the function it always ran
    Given the function behind "references backfill-medium" records what it is given
    And the function behind "knowledge runs run-cloud-stage" records what it is given
    When the person types "papyrus --auth iam references backfill-medium --dry-run"
    Then the function behind "references backfill-medium" was given "--dry-run"
    When the person types "papyrus knowledge runs run-cloud-stage --stage export --auth iam"
    Then the function behind "knowledge runs run-cloud-stage" was given "--stage export --auth iam"

  Scenario: An operator command run signed in is refused with the way to run it, while an editor command runs
    Given the person has signed in to "shipped.anth.us" only
    And the function behind "references backfill-medium" records what it is given
    And the function behind "knowledge concepts rename" records what it is given
    When the person types "papyrus references backfill-medium --dry-run"
    Then the CLI fails with exit code 1
    And the CLI error says "papyrus references backfill-medium is an operator command. Run it with AWS credentials: papyrus --auth iam references backfill-medium"
    And the function behind "references backfill-medium" was never called
    When the person types "papyrus knowledge concepts rename --key person--ada --name Ada --actor human"
    Then the function behind "knowledge concepts rename" was given "--key person--ada --name Ada --actor human"

  Scenario: --help on an operator command prints its usage and never calls it
    Given the function behind "references backfill-medium" records what it is given
    And the function behind "knowledge topics write-config" records what it is given
    When the person types "papyrus references backfill-medium --help"
    Then the CLI output starts with "Usage: papyrus references backfill-medium"
    And the function behind "references backfill-medium" was never called
    When the person types "papyrus knowledge topics write-config --help"
    Then the CLI output starts with "Usage: papyrus knowledge topics write-config"
    And the function behind "knowledge topics write-config" was never called

  Scenario: A group lists its operator commands under their stage
    When the person types "papyrus references --help"
    Then the CLI output lists "make-catalog" under the stage "Intake"
    And the CLI output lists "list-duplicates" under the stage "Maintain"
    When the person types "papyrus knowledge runs"
    Then the CLI output lists "run-cloud-stage" under the stage "Operate"

  Scenario: Linking two References is the same command on the command line and on the hosted tools
    Given the person has signed in to "shipped.anth.us" only
    And the hosted handler of "references link-reference" answers with a link that was written
    When the person types "papyrus references link-reference ref-1 --to ref-2 --predicate supports --note 'Same budget figures' --json"
    Then the CLI output is the result papyrus_write returns for "references link-reference ref-1 --to ref-2 --predicate supports --note 'Same budget figures'"
    And the papyrus tool refuses "references link-reference ref-1 --to ref-2" because it writes

  Scenario: The editorial context pack is a read that agents fetch with papyrus
    Given the person has signed in to "shipped.anth.us" only
    And the hosted handler of "guidelines show-editorial-context" answers with a context pack
    When the person types "papyrus guidelines show-editorial-context --section news"
    Then the CLI output has the line "Mission: Plain reporting."
    And the papyrus tool returns the same pack for "guidelines show-editorial-context --section news"
    And papyrus_write refuses "guidelines show-editorial-context" because it only reads

  Scenario: An editor makes a Concept and tags a Reference with it, signed in
    Given the CLI is signed in to a site as an editor and has no AWS credentials
    And the site knows the concepts "containment" and "confinement problem"
    When the editor creates a concept with "papyrus references create-concept ref-1 --concept 'Information flow control' --note 'Named in the abstract'"
    Then the CLI asks the site to make a concept named "Information flow control"
    And the CLI asks the site to tag the Reference "ref-1" with the new concept
