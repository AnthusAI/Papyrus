Feature: An admin moves an agent up the automation ladder from the hosted tools
  A site's admin who works only through the MCP App adopts an agent and sets its rung there, with no command line (PPY-05512f). An agent in the admin's sign-in does it for them:
  the sign-in decides, not who is typing. The rules are the command line's own: adopting sets no rung, setting a rung is a dry run unless --apply, every change is a new version of
  the agent policy with who, when and why, and the site's agent-policy function checks the caller's own token again before it saves. The agents are the ones the site's deploy
  registered. After each step the answer names the next one, so nobody thinks an adopted agent is running when its rung is still off.

  Background:
    Given a site with the registered agent "rate", never adopted, and no agent policy

  Scenario Outline: The ladder is offered to every site's hosted tools
    When the hosted tools list what they offer on <site>
    Then they offer "procedures adopt" and "procedures set-rung" on papyrus_write

    Examples:
      | site                                 |
      | a backend with no tenant key         |
      | a backend serving several publications |

  Scenario: An agent in an admin's session adopts the agent and sets its rung
    When an agent in an admin's session sends "procedures adopt --id rate --responsibility rate" to papyrus_write
    Then the automation "rate" fills the responsibility "rate" and the ladder policy is still version 0
    And the automation "rate" records that "ada via mcp" adopted it
    When an agent in an admin's session sends "procedures set-rung --id rate --rung observe --reason 'Watch it for a week' --apply" to papyrus_write
    Then the agent policy is version 1 with "rate" at "observe"
    And that version records the admin "ada" and the reason "Watch it for a week"

  Scenario: Setting a rung is a dry run until it is told to apply
    When an agent in an admin's session sends "procedures set-rung --id rate --rung observe --reason 'Watch it'" to papyrus_write
    Then the answer says "dry-run", shows "rate" at "observe" as policy version 1, and the ladder policy is still version 0

  Scenario: Adopting with a dry run writes nothing
    When an agent in an admin's session sends "procedures adopt --id rate --responsibility rate --dry-run" to papyrus_write
    Then the automation "rate" fills no responsibility

  Scenario Outline: An editor's session is refused, whoever is typing
    When an agent in an editor's session sends "<command>" to papyrus_write
    Then the ladder command is refused saying "<words>"
    And the automation "rate" fills no responsibility
    And the ladder policy is still version 0

    Examples:
      | command                                                                 | words                                |
      | procedures adopt --id rate --responsibility rate                        | not an admin's                       |
      | procedures set-rung --id rate --rung observe --reason 'Let me' --apply  | Only an admin changes the agent policy |

  Scenario: The site's function refuses a token that is not an admin's, even when the tools let the call through
    When a session whose token is an editor's sends the rung change to the site's agent-policy function
    Then the ladder command is refused saying "Only an admin changes the agent policy"
    And the ladder policy is still version 0

  Scenario Outline: The limits of the command line hold
    When an agent in an admin's session sends "<command>" to papyrus_write
    Then the ladder command is refused saying "<words>"
    And the ladder policy is still version 0

    Examples:
      | command                                                                    | words                     |
      | procedures set-rung --id rate --rung prepare --reason 'More' --apply       | Set it to propose or lower |
      | procedures set-rung --id poet --rung observe --reason 'Try it' --apply     | poet is not an agent       |
      | procedures set-rung --id rate --rung observe --apply                       | Missing --reason           |
      | procedures set-rung --id rate --rung observe --reason 'x' --dir ./agents   | Unknown flag               |

  Scenario: A rung for one section, from the hosted tools
    When an agent in an admin's session sends "procedures set-rung --id rate --rung observe --reason 'One section' --scope section=security --apply" to papyrus_write
    Then "rate" is at "observe" for the section "security" and "off" elsewhere

  Scenario: An adopted automation moves only when its present responsibility is named
    Given the automation "rate" already fills "research"
    When an agent in an admin's session sends "procedures adopt --id rate --responsibility rate" to papyrus_write
    Then the ladder command is refused saying "add --from research"
    When an agent in an admin's session sends "procedures adopt --id rate --responsibility rate --from research" to papyrus_write
    Then the automation "rate" fills the responsibility "rate" and the ladder policy is still version 0
