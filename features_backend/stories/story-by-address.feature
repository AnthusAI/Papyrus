@backend @story-by-address
Feature: A Story is opened by its web address or public id
  Wherever a papyrus command takes a Story <id>, on the command line and over the hosted tools, reads and writes alike, it also takes the Story's
  eight-character public id, a public page address (with or without its slug, language prefix, query or trailing slash), the pre-switch slug-only address
  of a published Story, and a newsroom console address. One reader at the single point where a Story argument is read turns each into the lineage id, by
  keyed lookups only: a claim read, a language-group query, a slug-index query. An exact lineage id passes through with no read. An address on another
  site's host is refused, an unknown id says what was tried, and a tenant resolves only its own claims. Writes still quote --version-id and --revision.

  Background:
    Given a site "machines.example" with the published article "The sound", its Spanish edition and a second article "Other"

  Scenario: A lineage id costs no extra read
    When the command "stories show" is given the Story "the lineage id"
    Then the command receives the lineage id and the site was not read

  Scenario: The bare public id
    When the command "stories show" is given the Story "the public id"
    Then the command receives the lineage id and the answer says it was resolved from the public id

  Scenario Outline: A public or console address, whatever its slug, query or trailing slash
    When the command "stories show" is given the Story "<address>"
    Then the command receives the lineage id

    Examples:
      | address                                                               |
      | https://machines.example/articles/{id}/                               |
      | https://machines.example/articles/{id}/any-slug/?utm=1                |
      | /articles/{id}                                                        |
      | https://newsroom.machines.example/newsroom/stories/{id}              |

  Scenario: A language address opens that translation
    When the command "stories show" is given the Story "https://machines.example/es-419/articulos/{id}/el-sonido/"
    Then the command receives the Spanish lineage id

  Scenario: A language the Story does not have is refused
    When the command "stories show" is given the Story "https://machines.example/fr/articles/{id}/"
    Then the command is refused as not found saying "has no fr edition"

  Scenario: A console address with a version
    When the command "stories show" is given the Story "https://newsroom.machines.example/newsroom/stories/{id}/versions/3"
    Then the command receives the lineage id and version 3

  Scenario: A pre-switch slug-only address of a published Story
    When the command "stories show" is given the Story "https://machines.example/articles/the-sound/"
    Then the command receives the lineage id

  Scenario: The second Story of a related link
    When the related-link command is given the Story "the public id" and the second Story "https://machines.example/articles/{other}/other/"
    Then the command receives the lineage id and the second lineage id

  Scenario: Another site's address is refused naming the site
    When the command "stories show" is given the Story "https://shipped.example/articles/{id}/"
    Then the command is refused as invalid saying "not this site"

  Scenario: An unknown public id says what was tried
    When the command "stories show" is given the Story "00000000"
    Then the command is refused as not found saying "backfill-public-id-claims"

  Scenario: A Reference id is never read as a Story address
    When the command "references show" is given the Story "the public id"
    Then the command receives the public id unchanged
