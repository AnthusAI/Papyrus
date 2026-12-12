Feature: A reader can follow a correction after an editor withdraws the old comparison
  A newsroom publishes a corrected amount with its source and the tool that made the change.
  The same public page retains that dated correction after an editor suppresses the earlier text.

  Scenario: Publish, read and suppress one town budget correction
    Given a budget article whose sixth published version came from its twelfth private draft before rollout
    When an authenticated interactive agent publishes the correction with the council minutes, once an editor approves it
    Then the reader page compares the two amounts and identifies the version, agent and public source
    When an authenticated editor suppresses the old material for that correction
    Then the regenerated page retains the dated correction and omits the withdrawn amount
