Feature: Skills and guides teach only what exists, and say what needs the command line
  An agent connected only over MCP reads the same skills, guides and Story procedure notes as an agent with a checkout. A text that sends it
  to a command that is gone, to a command it cannot run without saying so, to a file it cannot open or to a tool that does not exist misleads
  it. The checks read every command a text names, in code blocks and in running text, and fail before a release.

  Scenario: A removed command name fails
    Given a packaged skill whose audience is editor contains the words "If `papyrus figures show-design-system` says the site has none"
    When the skill checks run
    Then they fail, naming the skill and "papyrus figures show-design-system"

  Scenario: A command the hosted tools cannot run must be marked
    Given a packaged skill whose audience is editor contains the words "run `papyrus figures render ./flow` on your machine"
    When the skill checks run
    Then they fail, naming the skill and "papyrus figures render ./flow"
    When the words become "run `papyrus figures render ./flow` (command line only) on your machine"
    Then the checks find nothing wrong

  Scenario: A whole section that runs on the command line says so once, in its heading
    Given a packaged guide holds a section "## Sign in (command line only)" whose text names "`papyrus login SITE`"
    When the guide checks run
    Then the checks find nothing wrong

  Scenario Outline: An editor skill cannot name what an MCP agent cannot reach
    Given a packaged skill whose audience is editor contains the words "<words>"
    When the skill checks run
    Then they fail, naming the skill and "<named>"

    Examples:
      | words                                                  | named                 |
      | use the `site_update_live` MCP tool                    | site_update_live      |
      | the `image_*` tools                                    | image_*               |
      | the syntax is in [the guide](../../agent-cli-guide.md) | agent-cli-guide.md    |
      | see [the procedure](../../../../docs/story-procedure.md) | ../../../../docs/story-procedure.md |
      | read `papyrus guide no-such-guide` first               | no-such-guide         |

  Scenario: A skill for procedure agents may point at files
    Given a packaged skill whose audience is agent contains the words "see [the procedure](../../../../docs/story-procedure.md)"
    When the skill checks run
    Then the checks find nothing wrong

  Scenario: A guide is checked the same way
    Given a packaged guide contains the words "`pull DIR` writes the stored files"
    When the guide checks run
    Then they fail, naming the guide and "pull DIR"

  Scenario: A Story procedure step's note is checked the same way
    Given a step's note points to "papyrus guide figures"
    When the step note checks run
    Then they fail, naming the step and "papyrus guide figures"

  Scenario: A served skill is a short spine with its long parts in references
    Given a packaged skill whose audience is editor has a SKILL.md of 200 lines
    When the skill checks run
    Then they fail, naming the skill and "references/*.md"

  Scenario: Every packaged skill, guide and step note passes
    When the checks run on every packaged skill, guide and step note
    Then the checks find nothing wrong
