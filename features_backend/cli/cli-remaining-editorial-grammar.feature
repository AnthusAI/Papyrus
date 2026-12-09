Feature: ideas, editions, videos and readers run on the papyrus grammar, and the other editorial commands joined existing groups
  Four groups moved whole to the grammar: ideas, editions, videos and a new readers group, which takes in the old proposals commands and the reader feedback
  export. The rating commands joined stories (an agent suggests stars and a person confirms them), the section and doctrine editing joined knowledge, and the
  maintenance commands joined system. Every old name answers with its new name and runs nothing. Each command that wraps an older function hands it the words
  after the command unchanged, and its --help runs nothing.

  Scenario Outline: An old command points to its new words
    When the person types "papyrus <old>"
    Then the CLI fails with exit code 2
    And the CLI error says "<message>"

    Examples:
      | old                                | message                                                                                    |
      | ratings confirm story-1            | 'ratings confirm' is now 'stories confirm-rating'.                                         |
      | sections update --id news          | 'sections update' is now 'knowledge sections update'.                                      |
      | proposals list                     | 'proposals list' is now 'readers list-proposals'.                                          |
      | messages list --kind form_submission | 'messages list' is now 'reviews list-submissions'.                                       |
      | home-page snapshot                 | 'home-page snapshot' is now 'system pages write-home-page-snapshot'.                       |
      | batch register-catalog --corpus-key x | 'batch register-catalog' is now 'system corpora register-catalog-in-batches'.           |
      | videos seed --dry-run              | 'videos seed' is now 'videos render-lead-stories'.                                         |
      | ideas digest --publication x       | 'ideas digest' is now 'ideas write-digest'.                                                |

  Scenario Outline: A removed group says where its commands went
    When the person types "papyrus <group>"
    Then the CLI fails with exit code 2
    And the CLI error says "<message>"

    Examples:
      | group     | message                                                       |
      | sections  | 'sections' is gone.                                           |
      | reader    | 'reader' is gone.                                             |
      | proposals | 'proposals' is gone.                                          |
      | items     | 'items' is gone.                                              |

  Scenario Outline: A command passes the words after it to the function it always ran
    Given the function "<target>" records the words it receives
    And the operator uses AWS credentials
    When the person types "papyrus <line>"
    Then the CLI succeeds and the function received "<words>"

    Examples:
      | target                                | line                                                                   | words                                  |
      | ideas.commands:digest_command         | ideas write-digest --publication x --json                              | --publication x --json                 |
      | editions_commands:editions_plan       | editions plan --date 2026-12-08 --dry-run                              | --date 2026-12-08 --dry-run            |
      | videoml.commands:videos_seed          | videos render-lead-stories --dry-run                                   | --dry-run                              |
      | proposals_commands:list_proposals_command | readers list-proposals --state draft --json                        | --state draft --json                   |
      | section_editing:sections_update       | knowledge sections update --id news --dry-run                          | --id news --dry-run                    |
      | newsroom_commands:newsroom_prune_attachments | system content prune-attachments --dry-run                      | --dry-run                              |
      | publication:publication_init_command  | system site create-publication --key k --name N                        | --key k --name N                       |
      | rating_cli:raise_review_command       | stories raise-rating-review --day 2026-12-08 --dry-run                 | --day 2026-12-08 --dry-run             |

  Scenario Outline: --help prints the usage and runs nothing
    Given the function "<target>" records the words it receives
    When the person types "papyrus <line> --help"
    Then the CLI succeeds and the function received nothing
    And the CLI output starts with "Usage: papyrus <line>"

    Examples:
      | target                                  | line                                  |
      | ideas.commands:synthesize_command       | ideas generate-from-digest            |
      | editions_commands:editions_purge        | editions purge                        |
      | videoml.commands:videos_attach          | videos attach                         |
      | proposals_commands:approve_proposal     | readers approve-proposal              |
      | home_page.commands:home_page_snapshot   | system pages write-home-page-snapshot |

  Scenario: The help lists the four groups under their jobs and none of the removed ones
    When the person types "papyrus help"
    Then the CLI output lists the group "ideas" under the job "Automation"
    And the CLI output lists the group "editions" under the job "Editorial & Visuals"
    And the CLI output lists the group "videos" under the job "Editorial & Visuals"
    And the CLI output lists the group "readers" under the job "Knowledge & Distribution"
    And the CLI output lists none of the groups "sections, reader, proposals, items, ratings, messages, batch, publication, home-page"

  Scenario: The readers group lists every verb under its stages
    When the person types "papyrus readers"
    Then the CLI output lists "file-proposal" under the stage "Proposals"
    And the CLI output lists "approve-proposal" under the stage "Decide"
    And the CLI output lists "list-vote-alerts" under the stage "Votes"
    And the CLI output lists "export-feedback" under the stage "Publish & Export"

  Scenario: An operator command needs AWS credentials
    When the person types "papyrus stories backfill-reference-links --site x"
    Then the CLI fails with exit code 1
    And the CLI error says "papyrus stories backfill-reference-links is an operator command. Run it with AWS credentials: papyrus --auth iam stories backfill-reference-links"

  Scenario: Translating section labels is an operator command
    When the person types "papyrus knowledge sections translate-labels --language es-419"
    Then the CLI fails with exit code 1
    And the CLI error says "papyrus knowledge sections translate-labels is an operator command."

  Scenario: An agent's rating suggestion is recorded as a suggestion
    Given a site on the papyrus tools whose rating handlers record what they are asked
    When the agent runs the rating command "stories suggest-rating story-a --stars 4" on papyrus_write
    Then the answer is ok and the suggestion handler was asked for "story-a" with 4 stars as an agent

  Scenario: An agent's attempt to confirm a rating is refused
    Given a site on the papyrus tools whose rating handlers record what they are asked
    When the agent runs the rating command "stories confirm-rating story-a" on papyrus_write
    Then the rating command is refused with "human_required"
    And no rating handler was asked to confirm

  Scenario: A person's confirmation on the command line becomes their rating
    Given a site on the papyrus tools whose rating handlers record what they are asked
    When the person confirms the rating of "story-a" on the command line
    Then the CLI succeeds and the confirm handler was asked for "story-a" as a person
