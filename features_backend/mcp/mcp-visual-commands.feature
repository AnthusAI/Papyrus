Feature: Agents work with pictures, figures and guidelines through the papyrus tools
  The images, figures and guidelines groups run on the hosted papyrus and papyrus_write tools with the person's own identity. An agent reads a round of
  pictures and one picture's record with a preview address, records its pick without touching the Story, checks a figure's source and a draft's text against
  the site's own rules, and changes the site's languages only against the revision it read. What spends money, writes the media storage or needs a browser
  or a folder on this machine is not offered on the hosted tools.

  Scenario: An agent lists and inspects the candidates of a round
    Given a site with MCP with a finished round of two pictures
    When the agent runs "images candidates list round-1" on papyrus
    Then the answer lists the pictures "candidate-1" and "candidate-2" and says the round is done
    When the agent runs "images candidates show candidate-1" on papyrus
    Then the answer holds the picture's model and a preview address and not its file path

  Scenario: An agent selects a picture without changing the Story
    Given a site with MCP with a finished round of two pictures
    When the agent runs "images candidates select candidate-2 --reason 'Calmest of the two'" on papyrus_write
    Then the answer records the pick of "candidate-2" by an agent with the reason "Calmest of the two"
    And the picture "candidate-2" is still ready and no Story was saved

  Scenario: Generating pictures is not offered on the hosted tools, applying and unapplying them is
    Given a site with MCP with a finished round of two pictures
    When the agent runs "images --help" on papyrus
    Then the help lists "candidates show" and "candidates select" and not "generate" or "pictures create"
    And the help lists "apply" and "unapply"
    When the agent runs "images generate --use cover --brief 'A cabinet'" on papyrus_write
    Then the answer is the error "unavailable"

  Scenario: A figure is checked against the site's design system and rules
    Given a site with MCP that stores the neutral design system
    When the agent checks the figure source with a missing alt text on papyrus
    Then the answer is not ok and names the missing alt text
    And the answer names the design system and the figure rules it checked against

  Scenario: A draft is checked against the site's guidelines
    Given a site with MCP whose writing guidelines avoid "game-changing"
    When the agent checks the draft "A game-changing day." with guidelines drafts check on papyrus
    Then the answer has one error finding for "game-changing"

  Scenario: Setting languages with a stale revision is refused
    Given a site with MCP whose language settings have the revision "2026-12-08T00:00:00Z"
    When the agent runs "guidelines set-languages --revision 2026-11-01T00:00:00Z --set-public es-419" on papyrus_write
    Then the answer is the error "stale_revision"
    And the language settings were not written
