Feature: A refusal's usage line says how to fix what was refused
  An agent reads a refusal's usage line first and runs what it says. When the command line itself is wrong, the usage is the command's syntax;
  when something else was refused, such as the declaration of who is doing the work, the lane, or the sign-in, the usage is the exact thing to
  do about that instead, because repeating the command's syntax sends the agent back to the same refusal.

  Scenario: An incomplete provenance declaration on the command line
    Given the command line declares provenance without modelVersionStatus
    When the agent types "stories list" at the command line, asking for JSON
    Then the refusal is "invalid_provenance"
    And its usage is the export of PAPYRUS_PROVENANCE with actorKind, executionMode, agentVendor, agentProduct, modelName and modelVersionStatus
    And its usage names "papyrus guide provenance"

  Scenario: An incomplete provenance declaration on the hosted tools
    When the agent sends "stories list" to the papyrus tool with provenance that lacks modelVersionStatus
    Then the refusal is "invalid_provenance"
    And its usage gives the provenance argument and the X-Papyrus-Provenance header with every required key
    And its usage names "papyrus guide provenance"

  Scenario: An operator command run without AWS credentials
    When the agent types "knowledge concepts merge person--a --into person--b --revision r-1" at the command line, asking for JSON
    Then the refusal is "forbidden"
    And its usage starts with "papyrus --auth iam knowledge concepts merge"

  Scenario: No site signed in
    Given no site is signed in and no site is configured
    When the agent types "stories list" at the command line, asking for JSON
    Then the refusal is "not_signed_in"
    And its usage is "papyrus login <site>"

  Scenario: A command line that is wrong in itself keeps the command's own usage
    When the agent types "stories list --colour red" at the command line, asking for JSON
    Then the refusal is "unknown_flag"
    And its usage starts with "papyrus stories list"
