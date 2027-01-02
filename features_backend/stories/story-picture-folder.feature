@backend @story-picture-folder
Feature: A Story's pictures are stored under its id, not its slug
  A slug changes while a Story is developed and an id never does. New pictures go in `assets/<id>/`, the eight hex characters of the Story's lineage id, so a slug
  change cannot strand a Story's files under a name nobody uses, and a new Story that takes the old slug does not share its folder. A picture already stored keeps
  its path (the body and front matter name it), so nothing moves and nothing breaks; the console and the CLI make the same folder. Nothing here reaches AWS.

  Scenario: A slug change does not change where new pictures go
    Given a Story with the lineage "content-item-a-1" and the slug "field-guide"
    When the Story's slug becomes "pi-oh-my-pi-and-pi-durable"
    Then a new picture "cover.png" is named under the Story's id folder both times

  Scenario: Another Story that takes the old slug gets its own folder
    Given a Story with the lineage "content-item-a-1" and the slug "field-guide"
    And another Story with the lineage "content-item-b-2" and the slug "field-guide"
    Then the two Stories' picture folders differ
