Feature: Reading the leads says what to read next
  `ideas leads list` hints at the first lead's page, and an empty list hints at reviewing the pending References, which is what gives the signals something to find.

  Scenario Outline: The list points at what to do next
    Given the answer to "ideas leads list" holds <count> leads
    When the hints for "ideas leads list" are chosen
    Then a hint "<id>" of kind "<kind>" has a command that starts "<command>"

    Examples:
      | count | id                          | kind        | command                                        |
      | 2     | ideas.leads.list-to-show    | recommended | papyrus ideas leads show lead-000000000001     |
      | 0     | ideas.leads.empty-curation  | related     | papyrus references list --status pending       |
