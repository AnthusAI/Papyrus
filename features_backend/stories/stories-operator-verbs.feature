Feature: The remaining stories commands run on the unified grammar
  The stories commands that were left on the old command line now have grammar names. Four became typed commands an agent can run over MCP: add-note, suggest-links,
  list-scheduled and suggest-publish-time. The rest keep their old function and take the words after the command unchanged.

  Scenario: A note from an agent is an agent note and a note from a person is a message
    Given a Story on a site that records notes
    When an agent adds a note naming itself "Claude"
    And a person adds a note on the command line
    Then the site was asked for an agent note from "Claude"
    And the person's note was posted as a message in the Story's thread

  Scenario: A hosted agent that does not name itself is named from its declared provenance
    Given a Story on a site that records notes
    When an agent adds a note without naming itself
    Then the site was asked for an agent note from "Fixture vendor Fixture client Fixture model"
    And the note was saved as an agent note and not as a person's message

  Scenario: Suggested links give the same answer on the command line and on papyrus
    Given a Story whose related content is already ranked
    When the person runs "stories links suggest story-1 --kinds articles" and an agent runs the same words on papyrus
    Then both answers are the same ranking

  Scenario: Listing the schedule and suggesting a publish time are reads
    Given an editor reads a Story on a site that schedules
    When the editor reads "stories scheduled list --states overdue,blocked" through papyrus
    And the editor reads "stories times suggest" through papyrus
    Then the site was asked to list with the states "overdue" and "blocked" and to suggest a time
    And both commands are reads

  Scenario Outline: A command passes the words after it to the function it always ran
    Given the function "<target>" records the words it receives
    And the operator uses AWS credentials
    When the person types "papyrus <line>"
    Then the CLI succeeds and the function received "<words>"

    Examples:
      | target                                          | line                                                    | words                       |
      | story_commands:stories_pull                     | stories export-files --story story-1 --body-file b.md --front-matter-file f.yml   | --story story-1 --body-file b.md --front-matter-file f.yml |
      | story_commands:stories_measure                  | stories measure-text --story story-1 --json             | --story story-1 --json      |
      | story_commands:stories_repair_versions          | stories repair-versions --story story-1 --dry-run       | --story story-1 --dry-run   |
      | story_commands:stories_localize_all_command     | stories localize-all --language es-419 --dry-run        | --language es-419 --dry-run |
      | story_writing:stories_draft                     | stories write-draft --story story-1 --dry-run           | --story story-1 --dry-run   |
      | concept_tags_commands:stories_check_links       | stories list-link-problems --story story-1              | --story story-1             |

  Scenario Outline: --help prints the usage and runs nothing
    Given the function "<target>" records the words it receives
    When the person types "papyrus <line> --help"
    Then the CLI succeeds and the function received nothing
    And the CLI output starts with "Usage: papyrus <line>"

    Examples:
      | target                                 | line                          |
      | story_commands:stories_head_index      | stories backfill-head-index   |
      | story_writing:stories_outline          | stories write-outline         |

  Scenario: An operator command is refused without AWS credentials
    When the person types "papyrus stories repair-versions --story story-1"
    Then the CLI fails with exit code 1
    And the CLI error says "papyrus stories repair-versions is an operator command"
