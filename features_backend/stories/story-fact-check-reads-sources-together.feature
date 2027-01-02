Feature: The citation check reads a draft's sources at the same time
  A hosted call is given about half a minute. A long article cites dozens of sources, and reading them one after another
  took longer than that, so the check could not be recorded however good the answers were. The check reads every source
  at once and then judges each answer against what was read, so its findings are the same as before and only faster.

  Scenario: Twelve slow sources are read at the same time
    Given a draft that cites twelve sources, each of which takes a moment to answer
    When the citation check is run on answers that confirm every source
    Then more than one source was being read at the same moment
    And every source was read exactly once
    And the check is judged on what each source said
