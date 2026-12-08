Feature: Agents use one command grammar through two tools
  A site with MCP lists papyrus, which runs the commands that read, and papyrus_write, which runs the commands that
  change something. An agent finds the commands with three layers of help and workflow guides, then runs a command as one line of text.
  A command runs only where the site offers it, and every failure comes back in one envelope with the exact usage line to fix the call.

  Scenario: A staff identity is offered papyrus and papyrus_write and no per-command tool
    Given an editor connected to a site with MCP
    When the editor lists the tools the site offers
    Then the only tools are papyrus and papyrus_write
    And asking for the old tool "stories_show" by name is refused

  Scenario: The read tool is marked read-only and the write tool is not
    Given an editor connected to a site with MCP
    When the editor lists the tools the site offers
    Then papyrus is annotated read-only and papyrus_write is annotated as changing data

  Scenario: An agent discovers the groups by newsroom job with help
    Given an editor connected to a site with MCP
    When the editor runs "help" on papyrus
    Then the answer lists the groups under newsroom job headings
    And it ends by pointing to the group help

  Scenario: A group's help lists its commands by workflow stage with read and write tags
    Given an editor connected to a site with MCP
    When the editor runs "stories --help" on papyrus
    Then the answer lists the Story commands under their workflow stages tagged read or write

  Scenario: A command's help shows its usage, flags and examples
    Given an editor connected to a site with MCP
    When the editor runs "references reject --help" on papyrus
    Then the answer shows the usage line, the required note, an example and that it runs on papyrus_write

  Scenario: A workflow guide is served through the tool
    Given an editor connected to a site with MCP
    When the editor runs "guide curate-references" on papyrus
    Then the answer is the Markdown of that guide

  Scenario: The read tool refuses a write and names the write tool
    Given an editor connected to a site with MCP
    When the editor runs "references approve ref-1 --version-id v1 --revision r1" on papyrus
    Then the answer is the error "wrong_tool" naming papyrus_write

  Scenario: The read tool names the write tool before it asks for a write's missing flags
    Given an editor connected to a site with MCP
    When the editor runs "stories set-rating story-1 --stars 3" on papyrus
    Then the answer is the error "wrong_tool" naming papyrus_write
    And nothing was run

  Scenario: The write tool refuses a read and names the read tool
    Given an editor connected to a site with MCP
    When the editor runs "stories show story-1" on papyrus_write
    Then the answer is the error "wrong_tool" naming papyrus

  Scenario: A mistyped verb gets a suggestion and the group's usage
    Given an editor connected to a site with MCP
    When the editor runs "stories shw story-1" on papyrus
    Then the answer is the error "unknown_command" suggesting "show" with the usage of the stories group

  Scenario: A former command name points to its new name
    Given an editor connected to a site with MCP
    When the editor runs "stories next story-1" on papyrus
    Then the answer is the error "unknown_command" pointing to "stories next-steps"
    And nothing was run

  Scenario: A missing flag returns the command's exact usage line
    Given an editor connected to a site with MCP
    When the editor runs "references approve ref-1 --version-id v1" on papyrus_write
    Then the answer is the error "missing_argument" for "--revision" with the usage line of references approve

  Scenario: Story text arrives in body and is never run by a shell
    Given an editor connected to a site with MCP
    When the editor saves a revision whose command line holds shell syntax and whose body holds the Markdown
    Then the Story handler receives the Markdown as its body and the shell syntax as plain text

  Scenario: Approve and reject run the same Reference decision as the card
    Given an editor connected to a site with MCP
    When the editor approves one Reference and rejects another on papyrus_write
    Then the decision handler receives accept for the first and reject for the second

  Scenario: A command the site does not offer cannot be run through the papyrus tools
    Given an editor connected to a tenant-scoped site without a single-publication declaration
    When the editor runs "references search budget" on papyrus
    Then the answer is the error "unavailable"
    And the help of the site does not list the references group

  Scenario: A stale revision comes back in the envelope with the usage line
    Given an editor connected to a site with MCP
    When the editor approves a Reference whose revision has changed
    Then the answer is the error "stale_revision" with the usage line of references approve

  Scenario: A --site naming another site is refused
    Given an editor connected to a site with MCP
    When the editor runs "help --site other.example" on papyrus
    Then the answer is the error "unknown_site"

  Scenario: A Story read tells the card which commands the site runs
    Given an editor connected to a site with MCP
    When the editor runs "stories show story-1" on papyrus
    Then the result carries the commands the card may offer, in the site's words
    And a result that is not a Story or a Reference carries none

  Scenario: A site that does not offer a command does not let the card offer it
    Given an editor connected to a tenant-scoped site without a single-publication declaration
    When the editor runs "stories show story-1" on papyrus
    Then the card commands include no Reference or review command
