@story-address
Feature: An editor opens a Story by its id, and the link always shows the current version
  A Story's newsroom link is /newsroom/stories/<id>: the same eight hex characters as its public address, claimed when the Story is created, so a
  draft has its link from its first day and no two Stories share one. The id selects the Story; the slug and the item id are not part of the link,
  so editing the slug breaks nothing. The link opens the Story's current version, whatever it is when the link is followed, so it is the link the
  newsroom, the CLI and the agents hand out (Ryan, 2026-12-11). A link to one version stays available for when a person means that version, and its
  page says plainly when a newer version exists. An id no Story holds is a plain not-found, never another Story.

  Scenario: The id alone opens the Story's current version, and the page offers that link to share
    Given a Story with one version in the local preview
    When the editor opens its newsroom address
    Then the Story opens and its link to share is its newsroom address

  Scenario: The current-version link opens a newer version once it is saved, and a version link says a newer one exists
    Given a Story with one version in the local preview
    When a second version is saved and the editor opens the Story's newsroom address and then the link of version 1
    Then the address opens the second version, and version 1's page says a newer version exists and links to the current one

  Scenario: An unpublished Story's preview link is copied from the newsroom
    Given a Story with one version in the local preview
    When the editor presses "Copy preview link"
    Then the Story's preview address is copied and shown, with who can read it

  Scenario: A browser that refuses the clipboard still shows the preview address
    Given a Story with one version in the local preview
    When the editor presses "Copy preview link" where the browser refuses to copy
    Then the preview address is shown to copy by hand, and nothing says it was copied

  Scenario: A published Story offers no preview link
    When the editor opens the newsroom address of a published Story
    Then there is no preview link to copy

  Scenario: The preview link is the one the command line gives
    Given a site that answers the Stories operations
    Then the newsroom asks the same operation as "papyrus stories preview link" and passes a refusal on in the site's words

  Scenario: An id no Story holds is a plain not-found
    When the editor opens the newsroom address of an id no Story holds
    Then the page says no Story has that id and opens no editor

  Scenario: The address is read through the claim, by language and version, with no scan
    Given a site whose claims and Stories are in a fake data API
    Then the claim names the Story, a language picks its translation, a version number picks that version, and an unknown id or version is a plain not-found

  Scenario: A link to a Story on the board opens it, however old it is
    Given a board whose Published column holds more Stories than it loads at first
    When the editor follows the board link of a Story further down than the loaded ones
    Then the Story's panel opens over the board, without reading the column down to it, and closing it leaves the plain board

  Scenario: A board link to a Story that is not there says so
    Given a board whose Published column holds more Stories than it loads at first
    When the editor follows a board link that names no Story
    Then the board says the Story is not there instead of showing nothing

  Scenario: The board reads the one Story a link names by its lineage
    Given a site whose claims and Stories are in a fake data API
    Then its current version is one small read, and a translation, a page or an unknown id is no Story of the board
