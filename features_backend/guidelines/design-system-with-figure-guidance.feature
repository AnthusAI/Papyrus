@cli
Feature: Figure guidance hands the agent the site's design system when it asks
  An agent that is about to draw a figure reads its guidance in several places: the figure rules, the shape library, a check of its figure, the editorial
  context pack and the figures skill. Each of those answers takes the same option, `--with-design-system` on the command line and in the command an agent
  sends to the hosted papyrus tool, and with it the answer carries the site's design system: its version, every figure role's colour in light and in dark,
  the type roles, the canvas, the fonts by name and size, the brand book and the component guidelines in full, and each worked example's figure.json. That is
  what an agent connected only over MCP, with no checkout and no shell, needs to draw in the house style, so it never has to fetch files to a folder first.

  The answer stays a size an agent can read: font files, component previews and example SVG sources are named, never inlined. A site that stores no design
  system gets a plain statement instead, with the rule never to invent a brand. Without the option the figure rules and a figure check still say in one line
  whether the site has a design system and how to fetch it. Everything runs against an in-memory backend; no site and no AWS account is reached.

  Background:
    Given a site that stores no design system yet

  Scenario: The figure rules come with the whole design system on the option
    Given a design system folder "native" in the native layout titled "Machines on Machines Figures", with a brand book and one component's guidelines
    And the folder "native" has been pushed with the reason "Native layout"
    When an agent runs "figures rules show --with-design-system" on the command line
    Then the printed text contains "Machines on Machines Figures, version 1"
    And the printed text lists the figure roles in light and in dark
    And the printed text contains "type role head (class t-head)"
    And the printed text contains "===== README.md ====="
    And the printed text contains "Neutral first; colour only where the idea is."
    And the printed text contains "===== components/Node/README.md ====="
    And the printed text contains "example examples/one:"

  Scenario: Font files, previews and example sources are named, never inlined
    Given a design system folder "native" in the native layout titled "Machines on Machines Figures", with a brand book and one component's guidelines
    And the folder "native" has been pushed with the reason "Native layout"
    When an agent runs "figures rules show --with-design-system --json" on the command line
    Then the JSON answer names the font files with their sizes and holds none of their bytes
    And the JSON answer names the component preview and the example's figure.svg without their text

  Scenario Outline: Every figure-guidance command takes the same option over MCP
    Given a design system folder "native" in the native layout titled "Machines on Machines Figures", with a brand book and one component's guidelines
    And the folder "native" has been pushed with the reason "Native layout"
    When an agent connected over MCP sends "<command> --with-design-system" to the papyrus tool
    Then the tool's answer carries design system version 1 with the dark colour of the "ground" role

    Examples:
      | command                  |
      | figures rules show       |
      | figures primitives show  |
      | skills show figures      |

  Scenario: A site with no design system says so, with the rule never to invent a brand
    When an agent runs "figures rules show --with-design-system" on the command line
    Then the printed text contains "This site stores no design system for figures. Never invent a brand"
    And the printed text contains "--neutral-default"

  Scenario: Without the option the figure rules end with a hint that names the option
    Given a design system folder "native" in the native layout titled "Machines on Machines Figures", with a brand book and one component's guidelines
    And the folder "native" has been pushed with the reason "Native layout"
    When an agent runs "figures rules show" on the command line
    Then the printed text contains "hint	recommended	papyrus figures rules show --with-design-system	This site has a design system for figures (version 1)"
    And the printed text does not contain "===== design system ====="
