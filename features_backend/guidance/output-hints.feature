Feature: An answer can carry hints about what to do next
  After a command, Papyrus can tell the agent what usually comes next. A hint names a real command with this answer's values filled in and says
  in one sentence why. It never runs anything, it never changes the answer it follows, and over the hosted tools it names only what this
  connection can run: a step that needs a person or another machine is said in words.

  Scenario Outline: A successful command carries a hint in JSON
    Given a figure that passes its check
    When an agent runs "figures check" on the figure as JSON on the command line
    Then the envelope has "ok" true and its usual result
    And the envelope's hints hold one hint "<id>" of kind "<kind>" whose command is "<command>"
    And the hint has a why of one sentence

    Examples: the hints of the packaged table
      | id                   | kind        | command                       |
      | figures.check.render | recommended | papyrus figures render ./flow |

  Scenario: The same hint in text mode
    Given a figure that passes its check
    When an agent runs "figures check" on the figure as text on the command line
    Then the last line is "hint", "recommended", the command and the why, separated by tabs

  Scenario: Nothing to say
    When an agent sends "skills list" to the papyrus tool
    Then the envelope has no hints key

  Scenario: Never more than three, required first
    Given five hints apply to one answer and one of them is required
    When the answer is built
    Then it carries three hints and the first is the required one

  Scenario: A hint over MCP names the tool that runs it
    Given a hint after "figures check" names a command that writes
    When an agent sends "figures check" with a figure that passes to the papyrus tool
    Then that hint's tool is "papyrus_write"

  Scenario: A step this connection cannot run is words for a person
    Given a figure that passes its check
    When an agent sends "figures check" with the figure to the papyrus tool
    Then no hint carries the command "papyrus figures render ./flow"
    And one hint is for "command-line" and says a person draws the pictures on a machine with Chrome

  Scenario: A broken condition never breaks the command
    Given a hint's condition after "figures check" raises an error
    When an agent sends "figures check" with a figure that passes to the papyrus tool
    Then the result is the figure check's own and the envelope has no hints key
