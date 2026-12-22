Feature: The automation ladder and a refused Story write say what to do next
  Two moments left an agent guessing. After procedures adopt an agent looked switched on while its rung was still off, and after a dry run of procedures set-rung nothing said the
  change was not saved. And a Story write refused because the Story had moved, or a publish held by an open step, named the problem but not, as a command, the way on.
  Each now carries a hint with the exact command. A refusal keeps its own code, message and usage line; the hint names a different command, the one to run first.

  Scenario Outline: Each step of the ladder names the next one
    Given a site with the registered agent "rate", never adopted, and no agent policy
    When an agent in an admin's session sends "<command>" to papyrus_write
    Then the hosted answer's hint is
      | id   | kind   | command   |
      | <id> | <kind> | <next>    |

    Examples:
      | command                                                                 | id                          | kind        | next                                                                          |
      | procedures adopt --id rate --responsibility rate                        | procedures.adopt.set-rung   | required    | papyrus procedures set-rung --id rate                                         |
      | procedures set-rung --id rate --rung observe --reason 'Watch it'        | procedures.set-rung.apply   | recommended | papyrus procedures set-rung --id rate --rung observe --reason 'Watch it' --apply |
      | procedures set-rung --id rate --rung observe --reason 'Watch it' --apply | procedures.set-rung.runbook | related     | papyrus procedures runbook show rate                                          |

  Scenario Outline: An adopted automation with no registered definition points to the list of agents
    Given a site with the registered agent "rate", never adopted, and no agent policy
    And the deploy registered no definition on "rate"
    When an agent in an admin's session sends "procedures adopt --id rate --responsibility rate" to papyrus_write
    Then the hosted answer's hint is
      | id   | kind     | command                         |
      | <id> | required | papyrus procedures runbook show |

    Examples:
      | id                          |
      | procedures.adopt.find-agent |

  Scenario: A dry run for one scope gives no line to repeat, because the line would lose the scope
    Given a site with the registered agent "rate", never adopted, and no agent policy
    When an agent in an admin's session sends "procedures set-rung --id rate --rung observe --reason 'One section' --scope section=security" to papyrus_write
    Then the hosted answer carries no hint

  Scenario Outline: A refused Story write names the command to run first, on <surface>
    Given a site that refuses a Story write with "<refusal>"
    When the agent sends "<command>" on <surface>
    Then the refusal keeps the code "<code>"
    And the refusal's hint "<id>" is required and has the command "<next>"

    Examples:
      | surface          | command                                                                    | refusal        | code             | id                        | next                                  |
      | the hosted tools | stories set-stage s-1 --version-id v-1 --revision r1 --stage reporting     | stale_version  | stale_revision   | stories.stale.read-again  | papyrus stories show s-1              |
      | the command line | stories set-stage s-1 --version-id v-1 --revision r1 --stage reporting     | stale_version  | stale_revision   | stories.stale.read-again  | papyrus stories show s-1              |
      | the hosted tools | stories publish s-1 --version-id v-1                                       | checklist-open | invalid_argument | stories.publish.open-steps | papyrus stories procedure show s-1   |
      | the command line | stories publish s-1 --version-id v-1                                       | checklist-open | invalid_argument | stories.publish.open-steps | papyrus stories procedure show s-1   |

  Scenario: Another refusal carries no hint that does not fit it
    Given a site that refuses a Story write with "refused"
    When the agent sends "stories publish s-1 --version-id v-1" on the hosted tools
    Then the refusal carries no hint
