Feature: Reading the packs says what to read next
  `ideas packs list` hints at the first pack's page, and an empty list hints at reviewing the pending References, which is what gives the signals something to find.

  Scenario Outline: The list points at what to do next
    Given the answer to "ideas packs list" holds <count> packs
    When the hints for "ideas packs list" are chosen
    Then a hint "<id>" of kind "<kind>" has a command that starts "<command>"

    Examples:
      | count | id                          | kind        | command                                        |
      | 2     | ideas.packs.list-to-show    | recommended | papyrus ideas packs show pack-000000000001     |
      | 0     | ideas.packs.empty-curation  | related     | papyrus references list --status pending       |
