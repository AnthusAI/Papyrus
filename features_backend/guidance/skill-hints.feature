Feature: An answer names the skill that covers this moment
  Skills hold judgement and order. An agent is pointed to the right one when it applies, with the one command that loads it, and to one part
  of a skill when only that part is needed. A skill names its own moments in its front matter, so no command has a skill written into it,
  and the server, which cannot know whether a skill was read, names a skill only where a job starts and never when the call shows it in use.

  Scenario: The illustration step names the picture skills
    Given the next step of the Story "story-1" is "illustration"
    When the answer to "stories procedure show story-1" is built
    Then a hint of kind "skill" names the skill "figures" with the command "papyrus skills show figures"
    And a hint of kind "skill" names the skill "image-work" with the command "papyrus skills show image-work"
    And each skill hint's why is that skill's summary

  Scenario: A skill hint points to one part of a skill
    Given the skill "image-work" maps "after: images candidates create" to the file "references/credit.md"
    When the answer to "images candidates create" with an upload is built
    Then a hint of kind "skill" has the command "papyrus skills show image-work --file references/credit.md"
    And that file is in the skill's folder

  Scenario: No skill hint when the call shows the skill is in use
    When an agent sends "figures check" with metadata that holds audience, shows, complements and surrounding_text to the papyrus tool
    Then no hint of kind "skill" names "figures"
    When an agent sends "figures check" with metadata that leaves them out to the papyrus tool
    Then a hint of kind "skill" names the skill "figures" with the command "papyrus skills show figures"

  Scenario: A group's help names its skill
    When an agent asks the papyrus tool for "figures --help"
    Then the help ends with "Recipe: papyrus guide check-a-figure" and "Skill: papyrus skills show figures"

  Scenario: Over MCP a hint never names a skill for procedure agents
    Given a skill whose audience is agent maps "after: references approve"
    When the answer to "references approve" is built for the papyrus_write tool
    Then no hint names that skill
    When the same answer is built for the command line
    Then a hint names that skill

  Scenario Outline: A skill's front matter must name things that exist
    Given a packaged skill's front matter has the summary "<summary>" and maps "<entry>"
    When the skill checks run
    Then they fail, naming the skill and "<named>"

    Examples:
      | summary                     | entry                             | named                 |
      | Covers drawing a figure.    | after: figures chek               | figures chek          |
      | Covers drawing a figure.    | step: draw-it                     | draw-it               |
      | Covers drawing a figure.    | group: pictures                   | pictures              |
      | Covers drawing a figure.    | after: figures check, unless: maybe | maybe               |
      | Simply covers everything.   | group: figures                    | simply                |

  Scenario: A skill's summary is short
    Given a packaged skill's summary is longer than 140 characters
    When the skill checks run
    Then they fail, naming the skill and "at most 140"
