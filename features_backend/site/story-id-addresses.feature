Feature: A site can address its Stories by a stable id so that a slug is never part of where a page is stored
  A publication that sets urls.storyAddress to "id" serves each Story at /articles/<id>/<slug>/. The id is eight hex characters worked out from the
  Story's language group, so every version and every translation of a Story has the same one; the slug after it is decoration that names the Story for
  readers and search engines. The page is stored once under the id, so an editor can change a slug at any time without a deleted page. Papyrus implements no redirect mechanism: a site that
  switches to id addresses loses its old slug-shaped addresses, which answer not found.
  A site that does not opt in is served exactly as before.

  Scenario: Every version and every translation of a Story has the same id
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    Then the id site stores the pages "articles/8100ac59/index.html" and "es/articles/8100ac59/index.html"
    And no stored page of the article "the-sound-now" has its slug in its key

  Scenario: The canonical link, the sitemap, llms.txt, the feed and the language links name the current slug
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
    And the id site llms.txt links to "/articles/8100ac59/the-sound-now/index.md"
    And the id site RSS feed links to "/articles/8100ac59/the-sound-now/"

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

  Scenario: Two Stories that pin one public id at the same moment cannot both be created
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When two editors create the articles "left" and "right" pinning the public id "0a0a0a0a" at the same moment
    Then exactly one of the two is created and the other is refused as public-id-taken

  Scenario: A Story claims its id when it is created, so a draft has a stable address from its first day
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When an editor creates the draft article "fresh"
    Then the id the draft article "fresh" computes belongs to it before it is published

  Scenario: A new Story whose computed id is already another Story's is given a fresh id, so no two Stories share one
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When another Story already holds the id the draft article "unlucky" would compute
    And an editor creates the draft article "unlucky"
    Then the draft article "unlucky" pins a different id of its own, which belongs to it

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

  Scenario: The backfill also claims the id of a Story that was never published
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English articles "first" and "second" are published holding the same pinned id "0c0c0c0c" with no claims
    And the draft article "early" was created before claims existed
    When the public id claims backfill runs
    Then it claimed 2 ids, reported 1 clash naming "0c0c0c0c", and exited with status 1
    And the id the draft article "early" computes belongs to it

  Scenario: A page that is not a Story cannot sit where the edge would serve a Story
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the site has an authored page at "notes/8100ac59/extra"
    When the site is projected with its authored page
    Then the id projection is refused naming the page "notes/8100ac59/extra/index.html"

  Scenario: The setting accepts only slug or id
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When the site is deployed with the address setting "random"
    Then the settings are refused saying urls.storyAddress is "slug" or "id"

  Scenario: A Story read from a folder of Markdown files is addressed by the id of its file
    A folder of content (papyrus system pages project --from-dir, the fixtures every site tests with) has no lineage: the id comes from the item id, file:<path>.
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When the folder of content with the article "news/the-sound.md" titled "The sound" is projected
    Then the id site stores the page "articles/bf8f1315/index.html"
    And the id site page "articles/bf8f1315/index.html" is canonical to "/articles/bf8f1315/the-sound/"

  Scenario: A site that does not opt in is served as before
    Given a site that writes in English and Latin American Spanish and does not say how its Stories are addressed
    And the English article "the-sound" is published
    And the English article "the-other" is published
    Then the id site stores the page "articles/the-sound/index.html"
    And the id site page "articles/the-sound/index.html" is canonical to "/articles/the-sound/"
    And every stored page of the site is the same as for a site that names no address

  Scenario: At the switch a Story published before it keeps a real page at its old address; every other old address is gone, with no redirect
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English articles "story-01" to "story-12" are published
    And the English article "the-sound" is published with the alias "/old/the-sound/"
    And its Spanish edition "el-sonido" is published
    And the English article "the-other" is published
    And the English article "the-other" is renamed to "the-other-renamed"
    When the public id claims are claimed and the pre-switch addresses are recorded
    And the site now addresses its Stories by "id"
    Then the projection is not refused
    And the id site stores the page "articles/8100ac59/index.html"
    And the old page "articles/the-sound/index.html" is the same page as "articles/8100ac59/index.html"
    And the old page "articles/the-sound/index.md" is the same page as "articles/8100ac59/index.md"
    And the old page "es/articles/el-sonido/index.html" is the same page as "es/articles/8100ac59/index.html"
    And the id site page "articles/the-sound/index.html" is canonical to "/articles/8100ac59/the-sound/"
    And the old page "articles/the-other-renamed/index.html" is still served
    And the old address "/articles/the-other/" is not found
    And the old address "/old/the-sound/" is not found
    And no id site sitemap lists "/articles/the-sound/"
    And no id site sitemap lists "/es/articles/el-sonido/"
    And the id site RSS feed does not link to "/articles/the-sound/"
    And the new address "/articles/8100ac59/the-sound/" is served by the page "articles/8100ac59/index.html"
    And no key other than pages and state was written

  Scenario: A pre-switch Story's old page follows every later publish, and a slug edit adds no old-style page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When the public id claims are claimed and the pre-switch addresses are recorded
    And the site now addresses its Stories by "id"
    And the English article "the-sound" is published again with the slug "the-sound-now"
    Then the old page "articles/the-sound/index.html" is the same page as "articles/8100ac59/index.html"
    And the id site page "articles/the-sound/index.html" is canonical to "/articles/8100ac59/the-sound-now/"
    And the old address "/articles/the-sound-now/" is not found

  Scenario: A Story first published after the switch has no slug-only page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When the public id claims are claimed and the pre-switch addresses are recorded
    And the site now addresses its Stories by "id"
    And the English article "fresh" is published
    Then the id site stores the page "articles/d098ab5e/index.html"
    And the old address "/articles/fresh/" is not found

  Scenario: Taking a pre-switch Story down removes its old page with its id page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When the public id claims are claimed and the pre-switch addresses are recorded
    And the site now addresses its Stories by "id"
    And the English article "the-sound" is taken down
    Then the old address "/articles/the-sound/" is not found

  Scenario: The pre-switch addresses are recorded once, and only for Stories that hold a claim
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When the pre-switch addresses are recorded
    Then recording them is refused saying to run the claims backfill first
    When the public id claims are claimed and the pre-switch addresses are recorded
    Then the claim of "8100ac59" records the old page "articles/the-sound/index.html" for "en"
    When the pre-switch addresses are recorded
    Then recording them is refused saying the set is frozen

  Scenario: The deploy render reports no redirect counts
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    And the English article "the-other" is published
    When the site now addresses its Stories by "id"
    Then the deploy render report has no redirect or legacy-source key

  Scenario: Editing a slug after the switch writes no other page and deletes no page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And the English article "the-sound" is published again with the slug "the-sound-later"
    Then the edit wrote only pages and state and deleted no page
    And the stored state of "the-sound-v1" remembers no former page
    And the id site page "articles/8100ac59/index.html" is canonical to "/articles/8100ac59/the-sound-later/"

  Scenario: A forwarding page stored at a Story's old address survives the Story's next publish
    A site that moved to id addresses without recording pre-switch pages gets one-time forwarding pages written at the old addresses (PPY-326f67). Publishing the Story again must not delete the page of an address the Story no longer owns.
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When the site now addresses its Stories by "id"
    And a forwarding page is stored at "articles/the-sound/index.html"
    And the English article "the-sound" is published again with the slug "the-sound-now"
    Then the forwarding page "articles/the-sound/index.html" is still stored unchanged
    And the id site stores the page "articles/8100ac59/index.html"

  Scenario: A forwarding page survives the next publish when only the item-pages job rendered the site after the switch
    The deploys of MoM and Anth.us re-rendered through the item-pages job, which left every Story's remembered pages at its old slug addresses; the next publish of a Story deleted the forwarding page written there (PPY-326f67). A Story's remembered pages are the pages it owns now.
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    When the site now addresses its Stories by "id" and only the item-pages job renders its pages
    And a forwarding page is stored at "articles/the-sound/index.html"
    And a forwarding page is stored at "es/articles/el-sonido/index.html"
    Then the stored state of "the-sound-v1" no longer names the page "articles/the-sound/index.html"
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And its Spanish edition "el-sonido" is published again
    Then the forwarding page "articles/the-sound/index.html" is still stored unchanged
    And the forwarding page "es/articles/el-sonido/index.html" is still stored unchanged
    And the id site stores the page "articles/8100ac59/index.html"

  Scenario: A whole-site reconcile keeps a marked forwarding page and still deletes a real orphan page
    A forwarding page is a one-time object written outside Papyrus at an address a Story left; it carries the object metadata papyrus-inputs "forwarding-page" (PPY-1350ef). The reconcile reads that metadata with one HEAD per orphan candidate and keeps the page. A stray page nothing renders and nothing marked is still an orphan and is deleted.
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When the site now addresses its Stories by "id"
    And a marked forwarding page is stored at "articles/the-sound/index.html"
    And a page nothing renders is stored at "articles/stray/index.html"
    And the whole site is reconciled for orphan pages
    Then the forwarding page "articles/the-sound/index.html" is still stored unchanged
    And the page "articles/stray/index.html" is no longer stored
    And the reconcile did not list the page "articles/the-sound/index.html" as an orphan
