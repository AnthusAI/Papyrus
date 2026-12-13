Feature: papyrus guidelines reads and saves any kind of guidelines from the command line
  papyrus guidelines show, resolve, diff, save-version and list-versions work for every registered kind of guidelines (writing, image, video and any added later),
  for the site or one section. They run the same operations as the door and the MCP tools, so a flag, a tool and a TypeScript type cannot disagree. A signed-in
  person uses their own session and the backend applies their rights. save-version writes; diff shows what it would change and stores nothing. --help is
  answered from the grammar and sends nothing. The tests use an in-memory backend.

  Scenario: papyrus guidelines versions diff previews a change and save-version writes it
    Given a command line onto a publication with saved writing guidelines
    When an admin runs diff with a changed audience
    Then the answer previews the audience change and nothing new is stored
    When the admin runs save-version with the same document
    Then the saved writing guidelines are at version 2 with the audience "Engineers"

  Scenario: papyrus guidelines versions diff shows the change and saves nothing
    Given a command line onto a publication with saved writing guidelines
    When an admin runs diff with a changed tone and a removed binding constraint
    Then the answer lists the tone change and the removed constraint
    And no new guideline version is stored

  Scenario: papyrus guidelines resolve prints each field with where it came from
    Given a command line onto a publication with saved writing guidelines
    And a section "security" with its own tone and audience
    When an admin runs resolve for the section "security"
    Then every field in the answer names the layer it came from
    And the answer names both layers with their versions

  Scenario: show prints the version to pass to the next save
    Given a command line onto a publication with saved writing guidelines
    When an admin runs show for the writing guidelines
    Then the answer holds the document and the version id to pass as the version being replaced
    When an admin runs show for the video guidelines
    Then the answer says there are none and that the first save passes "none"

  Scenario: An editor cannot save and an agent cannot change a binding constraint
    Given a command line onto a publication with saved writing guidelines
    When an editor runs save-version
    Then the command fails because the caller is not authorised
    When an agent in an admin's session runs save-version dropping the binding constraint
    Then the command fails because a person is required and nothing new is stored

  Scenario: An agent saves guidelines for the admin whose session it runs in
    Given a command line onto a publication with saved writing guidelines
    When an agent in the admin's session saves a changed tone naming that admin and their words
    Then the saved writing guidelines are at version 2 with the tone "Plain."
    And the version history shows the agent and the admin it acted for
    When an agent in the admin's session saves naming a person whose session this is not
    Then the command is refused as not authorised and nothing new is stored

  Scenario: An agent saves the image guidelines on the operator lane for the person it names
    Given a command line onto a publication with saved writing guidelines
    When an agent on the operator lane saves the image guidelines with image review after the fact, naming the person, their words and itself
    Then the image guidelines are saved at version 1 and the version records the agent, the person and their words
    When an agent on the operator lane saves without naming a person
    Then the command is refused because it is not an admin and nothing new is stored
    When an agent on the operator lane, naming a person, drops the binding constraint
    Then the command fails because a person is required and nothing new is stored

  Scenario: The guideline commands an agent needs are reachable through the papyrus tools
    Given a command line onto a publication with saved writing guidelines
    Then the papyrus tools show, list, diff and save guidelines for an admin's agent under the same rules

  Scenario: The commands are generated from the one operation table
    Then the guideline commands, the MCP tools and the TypeScript types list the same five operations in the same order
    And the generated files are current
    And the CLI and the MCP tool print identical JSON for each guideline operation

  Scenario: papyrus guidelines --help sends nothing
    When an agent runs "papyrus guidelines save-revision --help" with no site and no sign-in
    Then the printed usage shows "--version-id" and says the command changes the site
    And no connection to a site was opened
