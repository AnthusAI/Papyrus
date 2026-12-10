Feature: Papyrus implements no redirect mechanism; old links simply stop working
  Ryan, 2026-12-09: "Papyrus implements no redirect mechanism; old links simply stop working." There is no redirect store (no CloudFront
  KeyValueStore), the projection writes no redirect, the edge function looks nothing up, and nothing maps an old address to a new one. An address
  that no page is stored at answers not found, whatever it once was: a retired or unpublished Story, a Story that was renamed, a site that moved
  to id addresses. What stays is routing by rule, not by memory of old addresses: the configured pattern rules, the trailing slash, the id route
  (a rewrite to the page stored at the id, not a redirect, kept as plain routing for the origin-request step) and Markdown negotiation. Every scenario goes through the real entry points: the
  projection (project, project_all, reconcile, the deploy render), the `stories retire` command and the real edge function source run under Node.

  Scenario: Projecting a renamed Story writes pages and state and nothing else
    Given a newest-first site of six published articles that has been projected
    And the feed article "bravo" is unpublished and projected
    When the feed article "bravo" is republished as "bravo-renamed" and projected
    Then the page "articles/bravo-renamed.html" mentions "bravo"
    And the page "articles/bravo.html" no longer exists
    And the incremental site store holds no redirect entry
    And the projection has no redirect store, and its reports have no redirect key
    And a fresh projection of everything finds nothing to change

  Scenario: A retired Story's address returns not found
    Given a site with the published stories "old-article" and "merged" in articles and "old-post" in notes
    When the story "old-article" is retired
    Then the page "articles/old-article.html" no longer exists
    And the old address "/articles/old-article.html" answers not found
    And the old address "/articles/old-article/" answers not found
    And the page "articles/merged.html" is served again
    And the incremental site store holds no redirect entry

  Scenario: An unpublished Story's address returns not found
    Given a newest-first site of six published articles that has been projected
    When the feed article "bravo" is unpublished and projected
    Then the page "articles/bravo.html" no longer exists
    And the old address "/articles/bravo.html" answers not found
    And the incremental site store holds no redirect entry

  Scenario: A site that moves to id addresses loses its old slug addresses, and the new id address serves
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    When the site now addresses its Stories by "id"
    Then the projection is not refused
    And the old address "/articles/the-sound/" is not found
    And the old address "/es/articles/el-sonido/" is not found
    And the new address "/articles/8100ac59/the-sound/" is served by the page "articles/8100ac59/index.html"
    And no key other than pages and state was written
    And the deploy render report has no redirect or legacy-source key
    When a reader requests "/articles/the-sound/"
    Then the edge serves "/articles/the-sound/index.html"
    And the edge answers with no redirect
    Given the edge routes Story addresses by id
    When a reader requests "/articles/8100ac59/the-sound/"
    Then the edge serves "/articles/8100ac59/index.html"
    And the edge answers with no redirect

  Scenario: The id route and the trailing-slash rule of the edge function still work
    Given a site addressed by id that publishes Markdown twins in directory style
    When a reader requests "/articles/0a1b2c3d/a-title-that-was-later-changed/"
    Then the edge serves "/articles/0a1b2c3d/index.html"
    And the edge answers with no redirect
    When a reader requests "/articles/0a1b2c3d/any-slug"
    Then the edge redirects permanently to "/articles/0a1b2c3d/any-slug/"
    And the Python twin answers the same

  Scenario: The edge function has no store and no lookup
    Then the edge function source has no KeyValueStore, no store lookup and no hashing
    And the edge function source imports nothing
