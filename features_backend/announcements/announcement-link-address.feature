Feature: An X post links to the Story's page at the address the site's URL settings give it, and never to a guessed one
  The projector names every Story's page from the urls settings of the site's projection.json: the style, the base path, the URL group of the Story's section
  or type, and on a site that addresses Stories by id the Story's public id. The announce agent and the announcement door are given the same settings
  (SITE_URLS_JSON) and name the page from them, so the link is right before the page is in the sitemap and whatever section the Story is in. Nothing is
  rebuilt from the section and the slug (PPY-8086a8). When the address is not known, nothing is drafted and the wake says why; the link guard still checks
  the page against the live sitemap before anything is sent.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles and Posts rated 5 stars, in Dry run

  Scenario: A Post is linked under the Posts segment whatever its section, before the sitemap lists it
    Given the site's URL settings serve Posts at "/posts/<slug>/" and Articles at "/articles/<slug>/"
    And the site's sitemap does not list the Story yet
    When a 5-star Post in the section "ai-safety" is published
    Then the post in the Delivery's words links to "https://machines.example/posts/<slug>/" with the announcement's tags
    And no address under "/ai-safety/" appears in the words

  Scenario: On a site that addresses Stories by id the link names the Story's id
    Given the site's URL settings serve Articles at "/articles/<id>/<slug>/"
    When a 5-star Article in the section "security" is published
    Then the post in the Delivery's words links to "https://machines.example/articles/<id>/<slug>/" with the announcement's tags

  Scenario: A function without the site's URL settings drafts nothing and says why
    Given the announce agent was not given the site's URL settings
    When a 5-star Post in the section "ai-safety" is published
    Then nothing is drafted for X
    And the wake says "no URL settings for the site"

  Scenario: A Story whose section and type have no page on the site is not drafted
    Given the site's URL settings declare only the section "security" and no Story types
    When a 5-star Post in the section "ai-safety" is published
    Then nothing is drafted for X
    And the wake says "give no page to the post type in the ai-safety section"
