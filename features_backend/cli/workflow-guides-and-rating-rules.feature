@cli
Feature: The workflow guides teach the whole job, and the help carries the rules that bind it
  An agent learns a job from one guide, not from two that overlap. The sign-in and lanes recipe is the getting-started guide, filing and tagging References is the
  curate-references guide, drawing a figure is check-a-figure, and the site's guidelines are in check-a-draft; the older recipes of those names are gone. A new guide, ratings,
  says how stars are set, suggested and confirmed and whose decision wins. A command's help ends with the guide it is a step of, and says the rules that bind it:
  rating a Reference approves it, a person's rejection wins over an agent's star, and a session with no browser signs in with papyrus login --remote. The documentation
  names only commands the registry knows. Nothing here reaches a real site.

  Scenario: The guide list has one guide for each job and none of the retired recipe names
    When an agent runs "papyrus guide --list"
    Then the command succeeded
    And the printed text names the tasks "getting-started", "curate-references", "check-a-figure", "check-a-draft", "ratings", "find" and "publish"
    And the printed text does not name the tasks "orientation", "file-reference", "tag-and-link", "figures" and "guidelines"

  Scenario: The ratings guide says whose decision wins
    When an agent runs "papyrus guide ratings"
    Then the command succeeded
    And the printed text starts with "# Ratings and stars"
    And the printed text contains "Three stars is the default"
    And the printed text contains "never overrides a rejection a person made"
    And the printed text contains "A person's rating always wins"
    And the printed text contains "Only a person may confirm"

  Scenario: Rating a Reference approves it, and a person's rejection wins over an agent's star
    When an agent runs "papyrus references set-rating --help"
    Then the command succeeded
    And the printed text contains "Rating a Reference approves it"
    And the printed text contains "never overrides a rejection a person made"
    And the printed text ends with "Recipe: papyrus guide ratings"
    When an agent runs "papyrus references reject --help"
    Then the printed text contains "A person's rejection wins over an agent's star"

  Scenario: A session with no browser can sign in remotely
    When an agent runs "papyrus login --help"
    Then the command succeeded
    And the printed text contains "--remote"
    And the printed text contains "--expect-email EMAIL refuses, and stores nothing, unless that person approved"
    And the printed text contains "--print-client only prints which sign-in client the site names"
    When an agent runs "papyrus guide getting-started"
    Then the printed text contains "papyrus login --remote SITE"

  Scenario: The group help ends with the guide that explains the group, and the skill that covers it
    When an agent runs "papyrus figures --help"
    Then the printed text contains "Recipe: papyrus guide check-a-figure"
    And the printed text ends with "Skill: papyrus skills show figures"
    When an agent runs "papyrus references --help"
    Then the printed text ends with "Recipe: papyrus guide curate-references"

  Scenario: The documentation and the guides name only commands the registry knows
    When the documentation, AGENTS.md and the guides are read for papyrus commands
    Then every papyrus group and command they show is a command of the registry
    And a command that does not exist is found when one is written
