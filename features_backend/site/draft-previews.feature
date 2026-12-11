Feature: An unpublished Story is served at its own id address as a draft, unless the site turns previews off
  Ryan, 2026-12-11 (epic PPY-8b3eb5, decision 12): "I don't care, I just want it to work. It doesn't need to be a secure secret, a draft is already
  semi-public since we show the revision history going back before the publication date anyway." On a site whose Stories are addressed by id, a Story that
  has never been published, or was taken down, is served at its own id address /<type base>/<id>/<slug>/ from the site's bucket, drawn as it would publish,
  with a large transparent DRAFT across it. It is never indexed: noindex, no canonical naming it as published, and no entry in the sitemap, the feeds,
  llms.txt or any listing. Previews are on by default; urls.draftPreviews set to false turns them off, and then the address answers not found. The page is
  written when the Story changes, never on a request: the viewer function serves it as it serves any id address.

  Scenario: A draft is served at its id address with the overlay and noindex, and nothing lists it
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the English article "work-in-progress" is saved as a draft and projected
    Then the id site page "articles/af602b3e/index.html" is a draft preview of "work-in-progress"
    And the draft page has the DRAFT overlay, noindex and no canonical link
    And no Markdown twin is written for the draft
    And no id site sitemap, feed, llms.txt or listing names the draft "work-in-progress"
    And the edge serves "/articles/af602b3e/work-in-progress/" from "/articles/af602b3e/index.html"

  Scenario: A published Story's page has no overlay
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    Then the id site page "articles/8100ac59/index.html" is not a draft preview

  Scenario: Publishing a draft replaces its draft page with the published page at the same address
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When the English article "work-in-progress" is saved as a draft and projected
    And the English article "work-in-progress" is published and projected
    Then the id site page "articles/af602b3e/index.html" is not a draft preview
    And an id site sitemap lists "/articles/af602b3e/work-in-progress/"

  Scenario: A spiked draft's page is taken down
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When the English article "work-in-progress" is saved as a draft and projected
    And the draft "work-in-progress" is spiked and projected
    Then the id site has no page "articles/af602b3e/index.html"

  Scenario: With previews off no draft page is written, and a full render takes down the ones there are
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    When the English article "work-in-progress" is saved as a draft and projected
    And the site turns draft previews off and renders everything
    Then the id site has no page "articles/af602b3e/index.html"
    When the English article "another-draft" is saved as a draft and projected
    Then the id site has no page for the draft "another-draft"

  Scenario: A reconcile keeps a draft page while previews are on
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the English article "work-in-progress" is saved as a draft and projected
    And the id site is reconciled
    Then the id site page "articles/af602b3e/index.html" is a draft preview of "work-in-progress"
