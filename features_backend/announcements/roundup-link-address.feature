Feature: A roundup links each Story at the address the site's URL settings give it, and never at a guessed one
  The projector names every Story's page from the urls settings of the site's projection.json: the style, the base path, the URL group of the Story's section or type,
  and on a site that addresses Stories by id the Story's public id. The newsletter function is given the same settings (SITE_URLS_JSON), the way the announce agent is, and a
  roundup draft links each Story from them, so the link is right before the page is in the sitemap and whatever section the Story is in. Nothing is rebuilt from the section and
  the slug and nothing is read from the sitemap. A Story the settings give no page to is not linked: it is left out of the issue with the reason, for an editor to see.

  Scenario: An Article is linked under its type's segment whatever its section, before the sitemap lists it
    Given a roundup site whose URL settings serve Articles at "/articles/<slug>/"
    When the Article "the-sound" in the section "ai-safety" is published and the roundup is drafted
    Then the draft links "the-sound" to "https://news.example.com/articles/the-sound/"
    And no address under "/ai-safety/" appears in the draft

  Scenario: On a site that addresses Stories by id the link names the Story's id
    Given a roundup site whose URL settings serve Articles at "/articles/<id>/<slug>/"
    When the Article "the-sound" in the section "security" is published and the roundup is drafted
    Then the draft links "the-sound" to its id address under "https://news.example.com/articles/"

  Scenario: A Story whose section the site declares keeps its section's segment
    Given a roundup site whose URL settings declare the section "security" at "/security/<slug>/" and serve Articles at "/articles/<slug>/"
    When the Article "patch-now" in the section "security" is published and the roundup is drafted
    Then the draft links "patch-now" to "https://news.example.com/security/patch-now/"

  Scenario: A Story the settings give no page to is left out with the reason and is not linked
    Given a roundup site whose URL settings declare only the section "security" and no Story types
    When the Article "patch-now" in the section "security" and the Article "the-sound" in the section "ai-safety" are published and the roundup is drafted
    Then the draft links "patch-now" to "https://news.example.com/security/patch-now/"
    And the draft's Left out section names "the-sound" without a link and says "give no page to the article type in the ai-safety section"
    And the issue carries 1 Story

  Scenario: A function without the site's URL settings drafts nothing and says why
    Given a roundup site whose function was not given the site's URL settings
    When the Article "the-sound" in the section "ai-safety" is published and the roundup is assembled manually
    Then the draft has no link to "the-sound"
    And the draft's Left out section names "the-sound" without a link and says "no URL settings for the site"
    And the issue carries 0 Stories
