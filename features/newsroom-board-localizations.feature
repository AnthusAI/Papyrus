@brand-agnostic
Feature: A Story is one card on the board, with its localizations on the card and in its detail view
  Ryan, 2026-12-12: "Our localizations show on the board as completely separate stories, which is confusing. Now we have one ID for the story that includes the
  localizations, right? Could we use that to set up the board so that each story only exists one time on the board, even if it also has localizations? We would add some
  localization UI to the detail view of the kanban board when you're looking at a story."

  A Story's translations share its language group, whose key is the original's lineage. The board shows the original as the card and never a translation as a card of its
  own. The card carries a small badge for each language with its state (`es-419 ✓ published`, `zh-Hans • draft`), and the Story's detail view has a Localizations section
  with each language's stage, status, last change and a link that opens it. Which row is the original is read from the rows, never from the shape of an id. The badges
  are read for the cards shown in batched requests of the language-group index (25 groups to a request), never a read for each card and never a scan. Starting a
  translation is the Translate action of the section (below). These scenarios use synthetic Stories and a fake index that counts
  its requests.

  Scenario: A published translation is not a card of its own
    Given a Story with a published Spanish translation and a draft Chinese translation
    When the board loads the Published column
    Then the column holds the English Story and not its Spanish translation
    And the board has one card for the Story

  Scenario: The card shows a badge for each translation
    Given a Story with a published Spanish translation and a draft Chinese translation
    When the board reads the localizations of its cards
    Then the badges read "es-419 ✓ published" and "zh-Hans • draft"

  Scenario: The detail view lists every language version with a link
    Given a Story with a published Spanish translation and a draft Chinese translation
    When an editor opens the Story on the board
    Then the Localizations section lists the original, the Spanish translation and the Chinese translation
    And each translation shows its status and last change and has a link that opens it
    And the section offers a Translate action that reads the site's languages

  Scenario: A board of sixty Stories reads its localizations in three requests
    Given 60 Stories on the board and a translation of every other one
    When the board reads the localizations of its cards
    Then it makes 3 batched requests and none for a single Story

  Scenario: A Story with many saved versions of a translation still lists it once
    Given a Story whose Spanish translation has five saved versions, more than a page
    When the board reads the localizations of its cards
    Then the Story shows one Spanish translation at its newest version

  Scenario: An id that contains two hyphens is not mistaken for a translation
    Given a Story whose own id ends in two hyphens and a hash
    When the board loads the Published column
    Then the Story is a card and its translation is not

  Scenario: Translate asks the same operation as the CLI and MCP
    Given a published Story whose site translates into Spanish, Chinese and Japanese
    When an editor chooses Japanese and presses Translate
    Then the console asks the Stories operation "localize" for that Story and language
    And the menu was filled from the operation "list_localizations", so it offers only the site's languages

  Scenario: A refusal is shown as the operation says it
    Given a Story the site will not translate into French
    When an editor asks for the French translation
    Then the refusal "not a language this site translates into" is shown and nothing is requested
