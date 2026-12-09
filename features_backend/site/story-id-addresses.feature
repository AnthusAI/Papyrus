Feature: A site can address its Stories by a stable id so that a slug is never part of where a page is stored
  A publication that sets urls.storyAddress to "id" serves each Story at /articles/<id>/<slug>/. The id is eight hex characters worked out from the
  Story's language group, so every version and every translation of a Story has the same one; the slug after it is decoration that names the Story for
  readers and search engines. The page is stored once under the id, so an editor can change a slug at any time without a redirect or a deleted page.
  A site that does not opt in is served exactly as before.

  Scenario: Every version and every translation of a Story has the same id
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    Then the id site stores the pages "articles/8100ac59/index.html" and "es/articles/8100ac59/index.html"
    And no stored page of the article "the-sound-now" has its slug in its key

  Scenario: The canonical link, the sitemap and the language links name the current slug
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    Then the id site page "articles/8100ac59/index.html" is canonical to "/articles/8100ac59/the-sound-now/"
    And the id site page "articles/8100ac59/index.html" lists hreflang "es" at "/es/articles/8100ac59/el-sonido/"
    And the id site page "es/articles/8100ac59/index.html" lists hreflang "en" at "/articles/8100ac59/the-sound-now/"
    And the id site page "articles/index.html" links to "/articles/8100ac59/the-sound-now/"
    And an id site sitemap lists "/articles/8100ac59/the-sound-now/"
    And no id site sitemap lists "/articles/the-sound-now/"

  Scenario: A Story can pin its id
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published with its public id pinned to "0a1b2c3d"
    Then the id site stores the page "articles/0a1b2c3d/index.html"
    And the id site page "articles/0a1b2c3d/index.html" is canonical to "/articles/0a1b2c3d/the-sound/"

  Scenario: Two different Stories with the same id are refused
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When an attempt is made to publish the English article "the-other" with its public id pinned to "8100ac59"
    Then the id projection is refused naming both Stories and the public id
    And the refused id projection wrote no page

  Scenario: An id that is also the slug of another Story at the same base is refused
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When an attempt is made to publish the English article "8100ac59" as a plain Story
    Then the id projection is refused saying the id is also a slug

  Scenario: Publishing refuses a pinned id that is malformed or already taken
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published through the publish entry point
    When an editor publishes the article "other" pinning its public id to "NOT-HEX"
    Then the id publish is refused as public-id-invalid
    When an editor publishes the article "other" pinning its public id to "8100ac59"
    Then the id publish is refused as public-id-taken

  Scenario: Two Stories that pin one public id at the same moment cannot both be published
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When two editors publish the articles "left" and "right" pinning the public id "0a0a0a0a" at the same moment
    Then exactly one of the two is published and the other is refused as public-id-taken

  Scenario: Republishing a Story keeps its claim and changing its pinned id gives the old one up
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When an editor publishes the article "mover" pinning its public id to "0a0a0a0a"
    And an editor publishes the article "mover" again pinning its public id to "0b0b0b0b"
    Then the id "0a0a0a0a" is free and the id "0b0b0b0b" belongs to the article "mover"
    When an editor publishes the article "newcomer" pinning its public id to "0a0a0a0a"
    Then the id publish succeeded

  Scenario: The backfill claims the id of every published Story and reports a clash
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English articles "first" and "second" are published holding the same pinned id "0c0c0c0c" with no claims
    And the English article "third" is published with no claim
    When the public id claims backfill runs
    Then it claimed 2 ids, reported 1 clash naming "0c0c0c0c", and exited with status 1
    When the public id claims backfill runs
    Then it claimed 0 ids, reported 1 clash naming "0c0c0c0c", and exited with status 1

  Scenario: A page that is not a Story cannot sit where the edge would serve a Story
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the site has an authored page at "notes/8100ac59/extra"
    When the site is projected with its authored page
    Then the id projection is refused naming the page "notes/8100ac59/extra/index.html"

  Scenario: The setting accepts only slug or id
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When the site is deployed with the address setting "random"
    Then the settings are refused saying urls.storyAddress is "slug" or "id"

  Scenario: A site that does not opt in is served as before
    Given a site that writes in English and Latin American Spanish and does not say how its Stories are addressed
    And the English article "the-sound" is published
    And the English article "the-other" is published
    Then the id site stores the page "articles/the-sound/index.html"
    And the id site page "articles/the-sound/index.html" is canonical to "/articles/the-sound/"
    And every stored page of the site is the same as for a site that names no address

  Scenario: Switching a site to id addresses redirects every old address before its page goes
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English articles "story-01" to "story-12" are published
    And the English article "the-sound" is published with the alias "/old/the-sound/"
    And its Spanish edition "el-sonido" is published
    And the English article "the-other" is published
    And the English article "the-other" is renamed to "the-other-renamed"
    When the site now addresses its Stories by "id"
    Then the projection is not refused
    And the id site stores the page "articles/8100ac59/index.html"
    And the id site no longer stores the page "articles/the-sound/index.html"
    And the old address "/articles/the-sound/" is sent to "/articles/8100ac59/the-sound/"
    And the old address "/articles/the-sound" is sent to "/articles/8100ac59/the-sound/"
    And the old address "/articles/the-sound/index.md" is sent to "/articles/8100ac59/index.md"
    And the old address "/articles/the-sound.md" is sent to "/articles/8100ac59/index.md"
    And the old address "/old/the-sound/" is sent to "/articles/8100ac59/the-sound/"
    And the old address "/es/articles/el-sonido/" is sent to "/es/articles/8100ac59/el-sonido/"
    And the old address "/es/articles/el-sonido/index.md" is sent to "/es/articles/8100ac59/index.md"
    And the old address "/articles/the-other/" is sent to "/articles/ba3185c5/the-other-renamed/"
    And no old address needs more than one hop
    And the redirect for "/articles/the-sound/" was put before the page "articles/the-sound/index.html" was deleted
    And the redirect for "/articles/the-sound/index.md" was put before the page "articles/the-sound/index.md" was deleted

  Scenario: The deploy render reports how many old addresses it redirects
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    And the English article "the-other" is published
    When the site now addresses its Stories by "id"
    Then the deploy render reports 8 legacy sources and a redirect store of 8 entries

  Scenario: Editing a slug after the switch writes no redirect and deletes no page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And the English article "the-sound" is published again with the slug "the-sound-later"
    Then the edit wrote no redirect and deleted no page
    And the stored state of "the-sound-v1" remembers no former page
    And the id site page "articles/8100ac59/index.html" is canonical to "/articles/8100ac59/the-sound-later/"
