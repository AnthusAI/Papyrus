Feature: Nothing in the Always-on initiative is turned on until each line of the readiness checklist names what proves it
  The checklist in docs/design/always-on-agents-architecture.md (section 18.1) has fifteen lines, and the order to turn things on (section 18.2) has fifteen steps. The page
  docs/always-on-release-readiness.md gives each line a number, names the specs and checks that prove it and the open work it waits on, and says how a pass is recorded on the
  board. This spec holds that page against the design and against the repository, so a line cannot lose its proof, a file it names cannot be renamed away, and a step of the
  order cannot disappear. It proves the page; the passes are recorded on the board each time something is turned on.

  Scenario: Every line of the design's checklist has a row, in order
    Given the release readiness page and the architecture's checklist
    Then the page has one row for each of the 15 lines of section 18.1, numbered R1 to R15 in order
    And each row repeats its design line

  Scenario: Every line names at least one file that proves it, and every file exists
    Given the release readiness page and the architecture's checklist
    Then every row names at least one spec or check
    And every spec or check a row names exists in the repository
    And every feature a row names is listed in its chapter

  Scenario: A line that waits on open work names it, and the work exists on the board
    Given the release readiness page and the architecture's checklist
    Then every row that waits on open work names a Kanbus issue that exists

  Scenario: The order has all of its steps and each step names the lines it needs
    Given the release readiness page and the architecture's checklist
    Then the order has the 15 steps of section 18.2 in order
    And every line a step needs is one of the lines of the page

  Scenario: The page says how a pass is recorded
    Given the release readiness page and the architecture's checklist
    Then the page tells the person to record each pass as a comment on the readiness task and says a failed line is never recorded as passed
