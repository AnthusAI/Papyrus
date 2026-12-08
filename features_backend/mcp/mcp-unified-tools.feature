Feature: Agents use one command grammar through two tools
  A site that turns on the unified tools lists papyrus, which runs the commands that read, and papyrus_write, which runs the commands that
  change something. An agent finds the commands with three layers of help and workflow guides, then runs a command as one line of text.
  A command runs only where its named tool does, and every failure comes back in one envelope with the exact usage line to fix the call.

  Scenario: The unified tools are offered only on a site that turns them on
    Given an editor connected to a site that has not turned on the unified tools
    When the editor lists the tools the site offers
    Then neither papyrus nor papyrus_write is listed
    And a site that turns them on lists both

  Scenario: The read tool is marked read-only and the write tool is not
    Given an editor connected to a site that has turned on the unified tools
    When the editor lists the tools the site offers
    Then papyrus is annotated read-only and papyrus_write is annotated as changing data

  Scenario: An agent discovers the groups by newsroom job with help
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "help" on papyrus
    Then the answer lists the groups under newsroom job headings
    And it ends by pointing to the group help

  Scenario: A group's help lists its commands by workflow stage with read and write tags
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "stories --help" on papyrus
    Then the answer lists the Story commands under their workflow stages tagged read or write

  Scenario: A command's help shows its usage, flags and examples
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "references reject --help" on papyrus
    Then the answer shows the usage line, the required note, an example and that it runs on papyrus_write

  Scenario: A workflow guide is served through the tool
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "guide curate-references" on papyrus
    Then the answer is the Markdown of that guide

  Scenario: The read tool refuses a write and names the write tool
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "references approve ref-1 --version-id v1 --revision r1" on papyrus
    Then the answer is the error "wrong_tool" naming papyrus_write

  Scenario: The write tool refuses a read and names the read tool
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "stories show story-1" on papyrus_write
    Then the answer is the error "wrong_tool" naming papyrus

  Scenario: A mistyped verb gets a suggestion and the group's usage
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "stories shw story-1" on papyrus
    Then the answer is the error "unknown_command" suggesting "show" with the usage of the stories group

  Scenario: A former command name points to its new name
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "stories next story-1" on papyrus
    Then the answer is the error "unknown_command" pointing to "stories next-steps"
    And nothing was run

  Scenario: A missing flag returns the command's exact usage line
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "references approve ref-1 --version-id v1" on papyrus_write
    Then the answer is the error "missing_argument" for "--revision" with the usage line of references approve

  Scenario: Story text arrives in body and is never run by a shell
    Given an editor connected to a site that has turned on the unified tools
    When the editor saves a revision whose command line holds shell syntax and whose body holds the Markdown
    Then the Story handler receives the Markdown as its body and the shell syntax as plain text

  Scenario: Approve and reject run the same Reference decision as the card
    Given an editor connected to a site that has turned on the unified tools
    When the editor approves one Reference and rejects another on papyrus_write
    Then the decision handler receives accept for the first and reject for the second

  Scenario: A command the site does not offer as a named tool cannot be run through the unified tools
    Given an editor connected to a tenant-scoped site without a single-publication declaration
    When the editor runs "references search budget" on papyrus
    Then the answer is the error "unavailable"
    And the help of the site does not list the references group

  Scenario: A stale revision comes back in the envelope with the usage line
    Given an editor connected to a site that has turned on the unified tools
    When the editor approves a Reference whose revision has changed
    Then the answer is the error "stale_revision" with the usage line of references approve

  Scenario: A --site naming another site is refused
    Given an editor connected to a site that has turned on the unified tools
    When the editor runs "help --site other.example" on papyrus
    Then the answer is the error "unknown_site"
