Feature: A Story a run makes from a finding closes direction, research and outline by their records
  Distinctive Mark's TTAB ruling analysis makes a Story from a Board decision the monitor found. No editor gave the Story a research direction, no reporter
  handed in a packet and no one wrote an outline, so those three steps stayed open on every ruling, and the agreed design never lets an agent mark a step
  not applicable. Ryan's ruling (2026-12-12): do the real steps. The run opens the Story's Assignment (its instructions are the direction), records what it
  found and the opinion it read as the Assignment's research packet, and saves an outline as the outline version before it saves the draft. Each step is
  closed by the record it reads, never by hand, and none is ever marked not applicable. A decision that already has a Story is found through its Reference,
  so a second Story is never made.

  Background:
    Given a ruling Story at the "reporting" stage made from a Board decision

  Scenario: The three steps are open before the run records them
    Then the Story's "direction" step is "not_done"
    And the Story's "research" step is "not_done"
    And the Story's "outline" step is "not_done"

  Scenario: The run records direction, research and outline, and then the draft
    When the run opens the Story's Assignment with the direction "Analyze the Board's decision in the opinion"
    And the run records its research from the opinion "https://ttab.example/opinion.pdf"
    And the run saves the outline and then the draft
    Then the Story's "direction" step is "done"
    And the Story's "research" step is "done"
    And the Story's "outline" step is "done"
    And the Story's "draft" step is "done"
    And none of those three steps is marked not applicable

  Scenario: A direction with no words is refused
    When the run opens the Story's Assignment with the direction ""
    Then the Assignment is refused saying it needs its direction

  Scenario: Research with no source read is refused
    Given the run opened the Story's Assignment
    When the run records research with no source
    Then the research is refused saying it needs a source

  Scenario: A decision whose opinion already has a Story is found, not made again
    Given the opinion is a Reference the Story cites
    Then the stories citing that Reference are the Story and nothing else
    And the stories citing an opinion nobody has used are none
