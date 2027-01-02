Feature: The deploy render removes the pages no edition writes any more
  The post-deploy render's drift check listed orphan pages on every deploy of Machines on Machines (349, then 403) and nothing ever removed them. Two
  kinds, both derived output that nothing renders:
  1. When a language's path segments are translated (/es/articles/ becomes /es/articulos/) the render writes the pages at the new addresses and
     the old ones answer not found (there are no redirects), but the listing pages at the old addresses stayed in the store. They are removed when the projector can prove the old address
     is that of a page written now.
  2. A paged Reference list names a chunk by the Reference that starts it, so a list that changes leaves the files of the chunks that went. The
     home-page task removed them for the primary language only (it listed `reference-lists/`), never for the language editions (`es/reference-lists/`,
     `zh/reference-lists/`): 336 of the 403 on 2026-12-09. The deploy render now removes them in every edition, and the home-page task does too.
  Any other orphan is only reported, as before.

  Background:
    Given a site that writes in English, Latin American Spanish and Simplified Chinese, with English at the root
    And Spanish is served under "es" and Chinese under "zh", and both are public with complete interface strings
    And the English article "the-sound" titled "The sound that can give away where you live" is published
    And its Spanish translation "el-sonido" is published

  Scenario: The listing pages of the old English segment are removed once their replacements are written
    Given the language segments are "es-419": articles is "articulos", concepts is "conceptos"
    And the Spanish edition still has its pages at the old addresses "es/articles/index.html" and "es/concepts/index.html"
    When the deploy render runs
    Then the page "es/articulos/index.html" exists and "es/articles/index.html" does not
    And the page "es/conceptos/index.html" exists and "es/concepts/index.html" does not
    And the deploy render report lists no orphan page and counts 4 pages removed as superseded (each listing and its Markdown twin)
    And the English page is still at "articles/the-sound/index.html"

  Scenario: A page that nothing proves is stale is reported and kept
    Given the language segments are "es-419": articles is "articulos", concepts is "conceptos"
    And the Spanish edition still has its pages at the old addresses "es/articles/index.html" and "es/concepts/index.html"
    And the store holds a page "es/leftover/index.html" that no address of the site explains
    When the deploy render runs
    Then the page "es/leftover/index.html" is kept and reported as the only orphan page

  Scenario: An old address whose replacement is not in the store yet is kept
    Given the language segments are "es-419": articles is "articulos", concepts is "conceptos"
    And the Spanish edition still has its pages at the old addresses "es/articles/index.html" and "es/concepts/index.html"
    When the superseded pages are removed before the new pages are written
    Then the page "es/articles/index.html" is kept and reported as an orphan page

  Scenario: A site that translates no segments keeps the pages at the English addresses
    When the deploy render runs
    Then the page "es/articles/index.html" exists and "es/articulos/index.html" does not
    And the deploy render report lists no orphan page and counts 0 pages removed as superseded

  Scenario: The chunk files of a paged Reference list that the list no longer has are removed in every language edition
    Because a chunk is named by the Reference that starts it, a list that changes leaves the files of the chunks that went. The English files were
    removed when the home-page snapshot changed, but the Spanish and Chinese ones (es/reference-lists/..., zh/reference-lists/...) were never listed, so
    Machines on Machines kept 336 of them (the log showed only the first 25, all es/) and counted them as drift on every deploy.
    Given the site has a page "wire" with paged Reference lists over 30 accepted References
    And every language edition still holds the files of 2 chunks that the lists no longer have
    When the deploy render runs
    Then the stale chunk files are gone from the primary language, Spanish and Chinese, and the current chunk files are kept
    And the deploy render report lists no orphan page and counts 18 pages removed as superseded

  Scenario: The home-page task finds the stale chunk files of every language edition
    Given the site has a page "wire" with paged Reference lists over 30 accepted References
    And every language edition still holds the files of 2 chunks that the lists no longer have
    Then the home-page task finds the 18 stale chunk files in all three editions, and no current one

  Scenario: A file under a list the site does not have is not taken for a stale chunk
    Given the site has a page "wire" with paged Reference lists over 30 accepted References
    And the store holds a page "es/reference-lists/gone/recent/c0123456789.json" that no address of the site explains
    When the deploy render runs
    Then the page "es/reference-lists/gone/recent/c0123456789.json" is kept and reported as the only orphan page
