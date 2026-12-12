Feature: The command line and the hosted tools explain announcements and hand-written X threads from start to finish
  Every announcements command has accurate help, but no command can say how the whole feature fits together. Two workflow guides do: `announcements` explains how Stories are chosen, how
  review, scheduling, spacing, budget and hashtags work, how a post is corrected or withdrawn and who may do what, and `x-threads` walks a person through writing and scheduling a
  hand-written multi-post X thread for a Story, in the newsroom console and on the command line. The guides, and the closing "Recipe:" line of the help of the commands they teach, reach the
  command line and the hosted papyrus tools from the same text, so neither can say less than the other. Nothing here reaches a real site.

  Scenario: The announcements overview explains the whole feature
    When the person types "papyrus guide announcements"
    Then the printed guide contains "How a Story is chosen"
    And the printed guide contains "Review and approval"
    And the printed guide contains "Scheduling and spacing"
    And the printed guide contains "Budget, prices and pausing"
    And the printed guide contains "Corrections and withdrawals"
    And the printed guide contains "Who may do what"
    And the printed guide contains "papyrus guide x-threads"

  Scenario: The x-threads guide names each step of writing and scheduling a thread
    When the person types "papyrus guide x-threads"
    Then the printed guide contains "Write the X thread"
    And the printed guide contains "papyrus announcements threads create"
    And the printed guide contains "papyrus announcements threads show"
    And the printed guide contains "papyrus announcements threads save-revision"
    And the printed guide contains "papyrus announcements deliveries preview"
    And the printed guide contains "papyrus announcements schedule"
    And the printed guide contains "at least two posts"
    And the printed guide contains "once, in the last post only"
    And the printed guide contains "never two"
    And the printed guide contains "articleThreads"
    And the printed guide contains "prices.mediaUpload"
    And the printed guide contains "human_required"

  Scenario: The older announcement command reference is still printed under its own name
    When the person types "papyrus guide announcement-commands"
    Then the printed guide contains "Announcement commands in full"

  Scenario Outline: The command line help of a thread command points to the x-threads guide
    When the person types "papyrus announcements <command> --help"
    Then the printed help ends with the line "Recipe: papyrus guide x-threads"

    Examples:
      | command      |
      | threads create |
      | threads show |
      | threads save-revision |
      | schedule     |

  Scenario: The command line help of the announcements group points to the overview
    When the person types "papyrus announcements --help"
    Then the printed help ends with the line "Recipe: papyrus guide announcements"

  Scenario: A command that is not a step of a thread has no thread recipe
    When the person types "papyrus announcements withdraw --help"
    Then the printed help does not mention "papyrus guide x-threads"

  Scenario: The hosted tools serve the x-threads guide and list both guides
    Given an editor connected to a site with MCP
    When the editor runs "guide --list" on papyrus
    Then the tool answer lists the guide topics "announcements" and "x-threads"
    When the editor runs "guide x-threads" on papyrus
    Then the tool answer's guide text contains "papyrus announcements threads create"
    And the tool answer's guide text contains "prices.mediaUpload"

  Scenario Outline: The hosted tools' help of a thread command points to the x-threads guide
    Given an editor connected to a site with MCP
    When the editor runs "announcements <command> --help" on papyrus
    Then the tool answer's help text ends with the line "Recipe: papyrus guide x-threads"

    Examples:
      | command      |
      | threads create |
      | threads show |
      | threads save-revision |
      | schedule     |

  Scenario: The hosted tools' help of the announcements group points to the overview
    Given an editor connected to a site with MCP
    When the editor runs "announcements --help" on papyrus
    Then the tool answer's help text ends with the line "Recipe: papyrus guide announcements"
