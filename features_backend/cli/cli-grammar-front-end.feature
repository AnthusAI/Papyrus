Feature: The papyrus command line runs the papyrus grammar
  A group that has moved to the grammar (today, sites) is served by the same words, help and handlers as the hosted papyrus tool. A group's words that have not moved keep their own commands and help. With several signed-in sites a command names its site with --site; nothing on the server remembers one.

  Scenario: Bare papyrus lists the new groups by job and no group is left outside the grammar
    When the person types "papyrus"
    Then the CLI output lists the groups today and sites under their newsroom job headings
    And the CLI output then lists no group as not yet in the new grammar

  Scenario: A moved group's help lists its commands by stage with read and write tags
    When the person types "papyrus sites --help"
    Then the CLI output lists "list" under the stage "Discover" tagged read

  Scenario: A command that wraps an older command is tagged by whether it can change the site
    When the person types "papyrus stories --help"
    Then the CLI output lists "list-link-problems" under the stage "Checklist & Links" tagged read
    And the CLI output lists "backfill-checklists" under the stage "Maintain" tagged write

  Scenario: A command's help shows its usage, flags and examples
    When the person types "papyrus today --help"
    Then the first line of the CLI output is "papyrus today [--day VALUE] [--time-zone VALUE] [--runs] [--attention-limit N] [--attention-next-token VALUE]"
    And the CLI output says it reads only, and shows the flags and an example

  Scenario: The guide lists one set of guides, the same ones the hosted tools serve
    When the person types "papyrus guide"
    Then the CLI output lists the workflow guides, the task recipes among them, and no second list
    And running "papyrus guide getting-started" prints that guide

  Scenario: --json prints the same envelope as the papyrus tool
    Given the site reports one responsibility that ran today
    When the person types "papyrus today --json"
    Then the CLI output is the envelope the papyrus tool returns for "today"

  Scenario: A command written to the verb rule works on the command line and on the papyrus tool
    Given the hosted handler of "stories versions list" answers with one saved version
    When the person types "papyrus stories versions list story-1 --json"
    Then the CLI succeeds with the answer of the hosted handler
    And the CLI output is the envelope the papyrus tool returns for "stories versions list story-1"

  Scenario: A mistyped command gets a suggestion and the usage line
    When the person types "papyrus today --dya 2026-12-07"
    Then the CLI fails with exit code 2
    And the CLI error says "Did you mean '--day'?" and shows the usage line of today

  Scenario: A removed word is an ordinary unknown command
    When the person types "papyrus stories set-stars"
    Then the CLI fails with exit code 2
    And the CLI error says "Unknown command 'stories set-stars'."
    And the CLI error names only current commands, and no removed one

  Scenario: With several signed-in sites a command that names none is refused with the list
    Given the person has signed in to "alpha.example" and "beta.example"
    When the person types "papyrus today"
    Then the CLI fails with exit code 2
    And the CLI error says "You can work on 2 sites; name one with --site: alpha.example, beta.example."

  Scenario: --site names a site by id or domain
    Given the person has signed in to "alpha.example" and "beta.example"
    And the site "beta.example" has the tenant id "beta-news"
    And the site reports one responsibility that ran today
    When the person types "papyrus today --site beta-news"
    Then the CLI succeeds and asked the backend of "beta.example"
    And running "papyrus --site alpha.example today" asks the backend of "alpha.example"

  Scenario: sites list shows every signed-in site with role and default
    Given the person has signed in to "alpha.example" and "beta.example"
    And the sign-in to "alpha.example" carries the group "admin"
    And the person has signed out of "beta.example"
    When the person types "papyrus --site alpha.example sites list"
    Then the CLI output has the line "* alpha.example  alpha.example  alpha.example  admin"
    And the CLI output has the line "  beta.example  beta.example  beta.example  signed out"

  Scenario: papyrus today shows what needs a person, what ran and what it cost
    Given the person has signed in to "alpha.example" only
    And the site reports one responsibility that ran today
    When the person types "papyrus today"
    Then the CLI output starts with "TODAY · 2026-12-07 (UTC)"
    And the CLI output has a line for "Editing" with its count and its cost

  Scenario: papyrus today lists runs only with --runs
    Given the person has signed in to "alpha.example" only
    And the site reports one responsibility that ran today
    When the person types "papyrus today"
    Then the CLI output has no run lines
    When the person types "papyrus today --runs"
    Then the CLI output has a run line for "Editing"

  Scenario: An operator command needs AWS credentials
    Given the group "sites" has the operator command "sites tidy" that wraps a CLI function
    When the person types "papyrus sites tidy"
    Then the CLI fails with exit code 1
    And the CLI error says "papyrus --auth iam sites tidy"
    When the person types "papyrus --auth iam sites tidy --all"
    Then the CLI function received the words "--all"
