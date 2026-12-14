Feature: An unpublished Story is served at its own id address as a draft, unless the site turns previews off
  Ryan, 2026-12-11: "I don't care, I just want it to work. It doesn't need to be a secure secret, a draft is already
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

  # Drafts on the index pages (Ryan, 2026-12-14: "a way to show the drafts on the index pages"). Index pages stay static: a drafts file and a script that reads it
  # only when the address has ?drafts. A site chooses it with urls.draftIndex, which is off until set, because the file names every draft.

  Scenario: A site that offers ?drafts writes a drafts file and its index pages read it only when asked
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the site offers ?drafts on its index pages
    And the English article "the-sound" is published
    When the English article "work-in-progress" is saved as a draft and projected
    Then the drafts file lists "work-in-progress" at "/articles/af602b3e/"
    And the article index page offers ?drafts by reading the drafts file only when the address has it
    And the Story page "articles/8100ac59/index.html" carries no ?drafts script
    And the id site page "articles/af602b3e/index.html" is a draft preview of "work-in-progress"

  Scenario: A site that does not offer ?drafts writes no drafts file and its index pages carry nothing
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the English article "work-in-progress" is saved as a draft and projected
    Then the site has no drafts file
    And the article index page carries no ?drafts script

  Scenario: Publishing a draft takes it out of the drafts file
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the site offers ?drafts on its index pages
    When the English article "work-in-progress" is saved as a draft and projected
    And the English article "work-in-progress" is published and projected
    Then the drafts file lists no draft

  Scenario: A spiked draft leaves the drafts file
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the site offers ?drafts on its index pages
    When the English article "work-in-progress" is saved as a draft and projected
    And the draft "work-in-progress" is spiked and projected
    Then the drafts file lists no draft

  Scenario: Turning previews off takes the drafts file down with the drafts
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the site offers ?drafts on its index pages
    And the English article "the-sound" is published
    When the English article "work-in-progress" is saved as a draft and projected
    And the site turns draft previews off and renders everything
    Then the site has no drafts file
    And the article index page carries no ?drafts script

  Scenario: A site that stops offering ?drafts takes the drafts file down at the next full render
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the site offers ?drafts on its index pages
    When the English article "work-in-progress" is saved as a draft and projected
    And the site stops offering ?drafts and renders everything
    Then the site has no drafts file
    And the id site page "articles/af602b3e/index.html" is a draft preview of "work-in-progress"
