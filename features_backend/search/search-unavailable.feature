@backend @search
Feature: A site with no search document still offers search and says it is not built
  `papyrus stories search` and `papyrus references search` stay in the command grammar on every site. On a site whose search document bucket is not wired yet (a deploy in
  progress) they answer "unavailable" with the rebuild instruction, so an agent knows what is missing instead of finding no command.

  Scenario: Search is offered and answers unavailable when the site has no search document
    Given a site with no search document bucket
    When an editor searches the Stories for "school" through the papyrus tool
    And an editor searches the References for "school" through the papyrus tool
    Then both searches fail as unavailable and name papyrus system search-document rebuild
    And the help still lists stories search and references search

  Scenario: Someone who is not an editor or admin is still refused
    Given a site with no search document bucket
    When a reader searches the Stories for "school" through the papyrus tool
    Then the search is refused, saying finding Stories is for editors and admins
