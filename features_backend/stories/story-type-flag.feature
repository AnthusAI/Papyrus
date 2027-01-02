@backend @story-type
Feature: An editor chooses a story's type from the CLI
  A story is an article, a post, or another type the site offers. `papyrus stories create --type post` makes the story with that type, and
  `papyrus stories update <lineage> --version-id <version-id> --revision <revision> --type post` changes the type of a story. The type is a lowercase name that
  is not a system type and not `untyped`. A story with no type is `untyped` and cannot be published until it has one. A published story that changes type gets a new
  draft and says so: the address of its page moves only when that draft is published. Nothing here reaches a real site, login or AWS.

  Scenario: A new story is made a post
    Given a site that offers the types "article" and "post"
    When an editor creates a story "A post" with type "post"
    Then the story is stored as a "post" with the type status "post#draft"

  Scenario: A new story with no type is untyped
    Given a site that offers the types "article" and "post"
    When an editor creates a story "No type" with no type
    Then the story is stored as an "untyped"

  Scenario: A name that is not a Story type is refused
    Given a site that offers the types "article" and "post"
    When an editor asks for the type "untyped"
    Then the command refuses it saying the value is not a type to choose
    When an editor asks for the type "Not A Type"
    Then the command refuses it saying the type is a lowercase name

  Scenario: An unpublished story changes type
    Given a site that offers the types "article" and "post"
    And a story "Switch me" with no type
    When an editor sets its type to "post"
    Then the story is stored as a "post" with the type status "post#draft"

  Scenario: A published story changes type in a new draft and its address waits for publication
    Given a site that offers the types "article" and "post"
    And a story "Switch me" with no type
    When the story is published and an editor sets its type to "article"
    Then the new draft has the type "article" and the answer says the address moves only when it is published
