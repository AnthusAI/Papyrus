Feature: The hint table is checked against the grammar
  A hint is advice an agent will act on, so a hint that names something that does not exist is worse than none. The hint table is data that
  anyone may edit, and the checks fail before a release when an entry names a command, flag, guide or skill that does not exist, when its
  words are long or padded, or when no example in these features shows it.

  Scenario Outline: An entry that names something wrong fails the checks, naming the entry
    Given the hint table holds an entry "test.entry" whose <field> is "<value>"
    When the hint checks run
    Then they fail, naming "test.entry" and "<named>"

    Examples:
      | field   | value                                            | named                        |
      | command | papyrus figures rendr ./flow                     | papyrus figures rendr ./flow |
      | command | papyrus figures rules show --with-everything     | --with-everything            |
      | learn   | papyrus skills show reference-intake             | audience is agent            |
      | learn   | papyrus guide no-such-guide                      | no-such-guide                |
      | why     | You may want to consider reading the rules.      | consider                     |
      | after   | figures chek                                     | figures chek                 |
      | when    | no_such_condition                                | no_such_condition            |

  Scenario: A required flag must be given or listed as needed
    Given the hint table holds an entry "test.entry" for "stories save-revision" with no "--reason" and no "--reason" in its needs
    When the hint checks run
    Then they fail, naming "test.entry" and "--reason"
    When "--reason" is listed in the entry's needs
    Then the checks find nothing wrong with "test.entry"

  Scenario: Every hint has an example
    Given the hint table holds an entry "test.unseen" that no guidance feature shows
    When the hint checks run
    Then they fail, naming "test.unseen" and "no example row"

  Scenario: The packaged table passes
    When the hint checks run on the packaged hint table
    Then they find nothing wrong
