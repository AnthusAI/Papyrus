Feature: Skills come from one place
  Each skill exists once, in the Papyrus package: `src/papyrus_content/data/skills/<name>/SKILL.md` and its supporting files. An editor's agent reads it with
  `skills list` and `skills show` on the papyrus tool or on the command line, a procedure agent loads the same folder, and the repository's own agents reach
  the editors' skills through links into it. A skill's front matter says who it is for: `editor` skills are served to connected agents, `agent` skills are
  loaded by procedure agents and never served. The checks that read every skill fail on a command it teaches that does not exist (the guidance chapter has the rest of those checks).

  Scenario: An editor's agent lists the skills over MCP
    Given a staff member is connected to a site's MCP server
    When the agent sends "skills list" to the papyrus tool
    Then every skill whose audience is editor is listed with its name and description
    And no skill whose audience is agent is listed

  Scenario: The same skill text on the command line and over MCP
    Given a staff member is connected to a site's MCP server
    When "papyrus skills show citation-check" runs on the command line
    And "skills show citation-check" is sent to the papyrus tool
    Then both print the same text
    And that text is the file in the package's skills folder

  Scenario: A supporting file is read by its path
    Given a staff member is connected to a site's MCP server
    And the skill "editorial-copyedit-cycle" has a supporting file "scripts/fetch_current.py"
    When the agent sends "skills show editorial-copyedit-cycle --file scripts/fetch_current.py" to the papyrus tool
    Then the file's text is printed
    When the agent sends "skills show editorial-copyedit-cycle --file ../figures/SKILL.md" to the papyrus tool
    Then the tool refuses with "invalid_argument" and the usage line "papyrus skills show <name> [--file VALUE] [--with-design-system]"

  Scenario: An unknown skill
    Given a staff member is connected to a site's MCP server
    When the agent sends "skills show no-such-skill" to the papyrus tool
    Then the tool refuses with "not_found" and names "skills list"

  Scenario: A skill for procedure agents is not served to a connected agent
    Given a staff member is connected to a site's MCP server
    When the agent sends "skills show reference-intake" to the papyrus tool
    Then the tool refuses with "not_found" and names "skills list"

  Scenario: The command line lists every packaged skill with its audience
    When "papyrus skills list" runs on the command line
    Then the printed list has a line for each packaged skill with its audience

  Scenario: A skill cannot teach a command that does not exist
    Given a packaged skill contains the line "papyrus references aprove ref-1"
    When the skill checks run
    Then they fail and name the skill and the line

  Scenario: An editor skill must say when a command runs only on the command line
    Given a skill whose audience is editor contains a "papyrus system" command that MCP does not serve
    When the skill checks run
    Then they fail and name the skill and the command

  Scenario: Every packaged skill passes the checks
    When the skill checks run on every packaged skill
    Then they find nothing wrong

  Scenario: No skill exists twice
    When the repository is searched for SKILL.md files
    Then each skill name is found in exactly one real folder
    And the top-level skills folder does not exist
