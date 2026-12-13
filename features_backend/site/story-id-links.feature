Feature: Every link to a Story names its current slug, and a link in a Story's body keeps working when the slug changes
  On a site that addresses its Stories by id, a Story lives at /articles/<id>/<slug>/ and the slug is decoration: the edge sends any slug to the Story of that
  id. A slug can change at any time, so everything that puts a Story's address in front of a reader asks one place for it (story_public_path) and names the slug
  the Story has now: a Concept page, the reader feed, a thread on the home page, a newsletter roundup, an X post, the address shown after a publish. A page path an
  editor types may carry any slug of a Story and still names the Story's page. A link in the body of another Story is never edited; the page rendered from it
  names where the linked Story is now, in the reader's language when it has been translated. A site that does not address its Stories by id is not touched.

  Scenario: A Concept page, the reader feed and a home-page thread name the current slug
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    Then the Concept page link of the article "the-sound" is "/articles/8100ac59/the-sound-now/"
    And the reader feed names the article "the-sound" at "/articles/8100ac59/the-sound-now/"
    And the home page thread anchor of the article "the-sound" is "/articles/8100ac59/the-sound-now/"

  Scenario: A site that does not address Stories by id keeps naming each Story by its slug
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    Then the Concept page link of the article "the-sound" is "/articles/the-sound-now/"
    And the reader feed names the article "the-sound" at "/articles/the-sound-now/"

  Scenario: A newsletter roundup names the current slug
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And the roundup is drafted from the site's URL settings
    Then the roundup links the article "the-sound" to "https://machines.example.test/articles/8100ac59/the-sound-now/"

  Scenario: An X announcement names the current slug and the link guard accepts the slug it was locked with
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And the article "the-sound" is announced on X with the link to its page as it is now
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And the link guard checks the locked X post
    Then the link guard accepts the post
    And the link guard names the Story's canonical page "https://machines.example.test/articles/8100ac59/the-sound-now/"
    And the link guard read the page at "https://machines.example.test/articles/8100ac59/the-sound-now/" and no other

  Scenario: The link guard still refuses a link that is another Story's
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And the English article "the-other" is published
    And the article "the-sound" is announced on X with a link to the page of "the-other"
    When the link guard checks the locked X post
    Then the link guard refuses the post saying the URL is not the Story's canonical published URL

  Scenario: The address reported after a publish names the current slug
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    Then the address reported for the article "the-sound" is "https://machines.example.test/articles/8100ac59/the-sound-now/"

  Scenario: An editor's page path with any slug of a Story names the Story's page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    Then refreshing the path "/articles/8100ac59/the-sound/" purges the paths "/articles/8100ac59/, /articles/8100ac59/index.html, /articles/8100ac59/index.md"
    And refreshing the path "/articles/8100ac59/the-sound-now/" purges the paths "/articles/8100ac59/, /articles/8100ac59/index.html, /articles/8100ac59/index.md"
    And inspecting the path "/articles/8100ac59/the-sound/" finds the Story "the-sound"
    And the stored page of the path "/articles/8100ac59/the-sound/" is "articles/8100ac59/index.html"

  Scenario: On a site that addresses Stories by slug a path that looks like an id address is an ordinary page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    Then refreshing the path "/articles/8100ac59/the-sound/" purges the paths "/articles/8100ac59/the-sound/, /articles/8100ac59/the-sound/index.html, /articles/8100ac59/the-sound/index.md"

  Scenario: A link in a Story's body to an earlier slug of another Story names the current slug
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And the English article "the-guide" is published with a body link to "/articles/8100ac59/the-sound/"
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And the English article "the-guide" is published again with a body link to "/articles/8100ac59/the-sound/"
    Then the id site page "articles/5478d57d/index.html" links to "/articles/8100ac59/the-sound-now/"
    And the id site page "articles/5478d57d/index.html" does not link to "/articles/8100ac59/the-sound/"
    And the stored text of the article "the-guide" still has the link "/articles/8100ac59/the-sound/"

  Scenario: A link in a body names the Story in the reader's language when it has been translated
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    And the English article "the-guide" is published with a body link to "/articles/8100ac59/the-sound/"
    And its Spanish edition of "the-guide" is published with a body link to "/articles/8100ac59/the-sound/"
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And the English article "the-guide" is published again with a body link to "/articles/8100ac59/the-sound/"
    And its Spanish edition of "the-guide" is published again with a body link to "/articles/8100ac59/the-sound/"
    Then the id site page "articles/5478d57d/index.html" links to "/articles/8100ac59/the-sound-now/"
    And the id site page "es/articles/5478d57d/index.html" links to "/es/articles/8100ac59/el-sonido/"
    And the id site page "es/articles/5478d57d/index.html" does not link to "/articles/8100ac59/the-sound/"

  Scenario: A link in a body to a Story with no translation keeps the original's current page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And the English article "the-guide" is published with a body link to "/articles/8100ac59/the-sound/"
    And its Spanish edition of "the-guide" is published with a body link to "/articles/8100ac59/the-sound/"
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And its Spanish edition of "the-guide" is published again with a body link to "/articles/8100ac59/the-sound/"
    Then the id site page "es/articles/5478d57d/index.html" links to "/articles/8100ac59/the-sound-now/"

  Scenario: A site that does not address Stories by id renders its body links as written
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    And the English article "the-guide" is published with a body link to "/articles/8100ac59/the-sound/"
    Then the id site page "articles/the-guide/index.html" links to "/articles/8100ac59/the-sound/"
