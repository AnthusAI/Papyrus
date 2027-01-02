Feature: One command line gives the same result on the command line and on the papyrus tool
  The papyrus CLI and the hosted papyrus tool read one grammar and one staff adapter. Here the same line runs through grammar_cli.run with --json and through
  call_unified_tool with the command, on one fake staff adapter that echoes the arguments it received, and the two JSON results must be equal. A change to
  either surface that alters a result fails here.

  Background:
    Given a site whose staff adapter gives fixed answers for stories, references and Today

  Scenario Outline: A read verb answers the same on both surfaces
    When the agent runs "<line>" on the command line with --json and on the papyrus tool
    Then the two JSON results are equal, and the only fields left out of the comparison are the surface-only ones named here: none

    Examples:
      | line                                |
      | stories show story-1                |
      | references search --query election  |
      | today                               |

  Scenario: A write with --dry-run answers the same on both surfaces
    When the agent runs "stories set-rating story-1 --version-id story-1-v1 --revision '["2026-12-01T00:00:00Z",null]' --stars 4 --dry-run" on the command line with --json and on the papyrus_write tool
    Then the two JSON results are equal, and the only fields left out of the comparison are the surface-only ones named here: none

  Scenario: A bad flag gets the same usage line on both surfaces
    When the agent runs "today --dya 2026-12-07" on the command line with --json and on the papyrus tool
    Then both results are the error "unknown_flag" with the same usage line "papyrus today [--day VALUE] [--time-zone VALUE] [--runs] [--attention-limit N] [--attention-next-token VALUE]"
