Feature: On a site that addresses its Stories by id a slug can change at any time, and nothing grows
  A Story at /articles/<id>/<slug>/ is selected by its id; the slug after it is decoration. So an editor changes a published Story's slug in the console or
  on the command line without a lock, without --force and without an alias; the Story is saved, republished and projected again, and the page keeps its key. No
  redirect is written and no page is deleted, however many times the slug changes, and the edge serves the old slug's address because it only reads the id. A
  feed names each Story by its id address without the slug, so its identity survives every slug edit; switching a site to id addresses changes the identities
  once, and nothing maps the old ones. A site that addresses its Stories by slug is unchanged: its slug is locked once published and the command line asks for
  --force, and its feed names each Story by its own address.

  Scenario: An editor changes a published Story's slug in the console
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When an editor saves the published article "the-sound" in the console with the slug "the-sound-now" and republishes it
    Then the save was not refused
    And the Story "the-sound" has the slug "the-sound-now" and no alias
    And the edit wrote no redirect and deleted no page
    And the id site page "articles/8100ac59/index.html" is canonical to "/articles/8100ac59/the-sound-now/"
    And the old slug's address "/articles/8100ac59/the-sound/" still serves "/articles/8100ac59/index.html"

  Scenario: The command line changes a published Story's slug without --force and without an alias
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the command "papyrus stories set-slug" changes the slug of the published article "the-sound" to "the-sound-now" without --force
    Then the command printed no refusal and the Story was republished and its page projected again
    And the Story "the-sound" has the slug "the-sound-now" and no alias
    And the edit wrote no redirect and deleted no page
    And the id site page "articles/8100ac59/index.html" is canonical to "/articles/8100ac59/the-sound-now/"
    And the old slug's address "/articles/8100ac59/the-sound/" still serves "/articles/8100ac59/index.html"

  Scenario: A site that addresses its Stories by slug still refuses a console slug change
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When an editor saves the published article "the-sound" in the console with the slug "the-sound-now" and republishes it
    Then the save was refused as slug-locked

  Scenario: A site that addresses its Stories by slug still asks for --force on the command line
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    When the command "papyrus stories set-slug" changes the slug of the published article "the-sound" to "the-sound-now" without --force
    Then the command was refused saying it needs --force
    And the Story "the-sound" still has the slug "the-sound"

  Scenario: A feed names each Story by its id address without the slug
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    Then the RSS feed names "About the-sound" with the identity "https://machines.example.test/articles/ID-of-the-sound/" not as a permalink
    And the Atom feed names "About the-sound" with the identity "https://machines.example.test/articles/ID-of-the-sound/"

  Scenario: A feed identity is the same after slug edits and after the whole site is rendered again
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    When the English article "the-sound" is published again with the slug "the-sound-now"
    And the English article "the-sound" is published again with the slug "the-sound-later"
    And the whole site is rendered again
    Then the RSS feed names "About the-sound-later" with the identity "https://machines.example.test/articles/ID-of-the-sound/" not as a permalink
    And the Atom feed names "About the-sound-later" with the identity "https://machines.example.test/articles/ID-of-the-sound/"

  Scenario: A site that addresses its Stories by slug names each feed entry by its own address
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by slug
    And the English article "the-sound" is published
    Then the RSS feed names "About the-sound" with the identity "https://machines.example.test/articles/the-sound/" as a permalink
    And the Atom feed names "About the-sound" with the identity "https://machines.example.test/articles/the-sound/"

  Scenario: Ten slug edits never call the redirect writer and delete no page
    Given a site that writes in English and Latin American Spanish, whose Stories are addressed by id
    And the English article "the-sound" is published
    And its Spanish edition "el-sonido" is published
    And the English article "the-other" is published
    And the whole site is rendered and its pages counted
    When the English article "the-sound" is published again with the slugs "the-sound-1" to "the-sound-10" one after another
    Then nothing called the redirect writer during the ten edits
    And every one of the ten edits deleted no page
    And the site stores the same pages as before
