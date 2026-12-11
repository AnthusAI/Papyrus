Feature: A hint names only what the caller's connection runs
  An agent connected over MCP can run only the commands the hosted tools offer, the ones its help lists. A hint that names a command the
  connection cannot run sends the agent to a dead end, so over MCP such a step is said in words for a person and names no command. The checks
  on the hint table fail when any hint, on either surface, would name a command that surface's help does not list.

  Background:
    Given a site that stores a design system at version 3 with a guide

  Scenario Outline: Reading the design system over MCP points only to what MCP runs
    When the agent reads "figures design show" over MCP
    Then a hint "<id>" of kind "<kind>" has the command "<command>"
    And no hint names "figures download-design-system" or "figures render" as a command
    And a hint "figures.design-show.download" is words for a person on the command line

    Examples:
      | id                        | kind        | command                             |
      | figures.design-show.guide | recommended | papyrus figures design show --guide |
      | figures.design-show.check | related     | papyrus figures check               |

  Scenario Outline: On the command line the same answer names the command-line steps
    When the agent reads "figures design show" on the command line
    Then a hint "<id>" has the command "<command>"

    Examples:
      | id                           | command                                                |
      | figures.design-show.download | papyrus figures download-design-system ./design-system |

  Scenario: The answer itself names no command; what to do next is the hints'
    When the agent reads "figures design show" over MCP
    Then the result names no papyrus command

  Scenario Outline: The checks fail a hint that would name a command a surface does not offer
    Given a hint entry "test.entry" after "figures design show" names "<command>" with words for a person "<words>"
    When the hint checks run
    Then <outcome>

    Examples:
      | command                         | words                                   | outcome                                                     |
      | papyrus figures render ./flow   | none                                    | they fail, naming "test.entry" and "no elsewhere words"      |
      | papyrus figures render ./flow   | A person renders it on their own machine. | the checks find nothing wrong with "test.entry"            |
      | papyrus figures rules show      | none                                    | the checks find nothing wrong with "test.entry"             |
