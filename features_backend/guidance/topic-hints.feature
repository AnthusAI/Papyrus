Feature: Reading a topic says what to do about it
  `topics show` hints at filing an idea for a topic no Story covers, and at linking the References that arrived after a Story's last version.

  Scenario Outline: A topic shown points at what to do next
    Given the answer to "topics show" is a topic that <situation>
    When the hints for "topics show" are chosen
    Then a hint "<id>" of kind "<kind>" has a command that starts "<command>"

    Examples:
      | situation              | id                          | kind        | command                                         |
      | no Story covers        | topics.uncovered.file-idea  | recommended | papyrus stories create --reference l1           |
      | has new evidence       | topics.evidence.link-story  | recommended | papyrus stories references link story-9         |
