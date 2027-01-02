@backend @story-create
Feature: A story made with a reference keeps the link and says when it could not be made
  `papyrus stories create --reference ID` makes the Story, then attaches the Reference as `based_on`. The Story's own `--type` (article, post) does not
  change that. The Story is made first and the answer says what happened to the link, so a Reference that cannot be linked never un-creates the Story and
  the answer names why. Nothing here reaches a real site.

  Scenario: A typed story keeps its reference as based_on
    Given a site that offers the types "article" and "post"
    When an editor creates a post "Typed" with a reference
    Then the command succeeds and the reference is attached as based_on

  Scenario: A reference that cannot be linked is named and the story stays
    Given a site that offers the types "article" and "post"
    When an editor creates a post "Keeps going" with a reference that cannot be linked because "no such Reference"
    Then the story was created
    And the answer says the reference was not linked because "no such Reference"
