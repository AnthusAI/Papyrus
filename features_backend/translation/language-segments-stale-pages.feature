Feature: The deploy render removes the pages an edition wrote before its path segments were translated
  When a language's path segments are translated (/es/articles/ becomes /es/articulos/) the render writes the pages at the new addresses and redirects the
  old ones, but the listing pages at the old addresses stayed in the site store. The post-deploy render's drift check listed them as orphan pages on
  every deploy (349 on Machines on Machines: es/articles/, es/concepts/, es/posts/ and the paged Reference lists of a translated page), and nothing ever
  removed them. They are not valid output: the Spanish edition writes none of them. The deploy render now removes an orphan page when the projector can
  prove it is the old address of a page written now and the old address already redirects. Any other orphan is only reported, as before.

  Background:
    Given a site that writes in English, Latin American Spanish and Simplified Chinese, with English at the root
    And Spanish is served under "es" and Chinese under "zh", and both are public with complete interface strings
    And the English article "the-sound" titled "The sound that can give away where you live" is published
    And its Spanish translation "el-sonido" is published

  Scenario: The listing pages of the old English segment are removed once their redirect exists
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

  Scenario: An old address whose redirect is not in the redirect store yet is kept
    Given the language segments are "es-419": articles is "articulos", concepts is "conceptos"
    And the Spanish edition still has its pages at the old addresses "es/articles/index.html" and "es/concepts/index.html"
    When the superseded pages are removed while the redirect store is empty
    Then the page "es/articles/index.html" is kept and reported as an orphan page

  Scenario: A site that translates no segments keeps the pages at the English addresses
    When the deploy render runs
    Then the page "es/articles/index.html" exists and "es/articulos/index.html" does not
    And the deploy render report lists no orphan page and counts 0 pages removed as superseded
