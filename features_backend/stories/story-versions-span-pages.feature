Feature: A Story with many long versions is read across every page of its version index
  The store ends a page of a Story's versions at a size limit as well as a row limit, so a Story whose versions carry long
  bodies spans several pages long before it has a hundred versions. Reading the Story, its checklist and its versions
  follows every page, so a long-worked Story stays readable and its checklist steps stay recordable. A lineage so large
  that it would need an unbounded read is still refused, and a Reference is read the same way.

  Scenario: A Story whose versions span three pages is read whole
    Given a Story with forty versions whose index answers twelve versions to a page
    When an editor's agent reads the Story
    Then the Story card shows the fortieth version as current
    And every page of the version index was asked for in turn

  Scenario: A lineage that never ends its pages is refused
    Given a Story whose version index always answers another page
    When an editor's agent reads the Story
    Then the read is refused because the Story has too many versions to resolve safely

  Scenario: A Reference whose versions span two pages is read whole
    Given a Reference with fifteen versions whose index answers ten versions to a page
    When an editor's agent reads the Reference
    Then the Reference card shows the fifteenth version as current
