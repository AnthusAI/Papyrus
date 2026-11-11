Feature: Retire a Story and redirect its address to another Story
  Merging two Stories into one article leaves the retired Stories' public addresses with nothing to say. `papyrus stories retire --story X --redirect-to Y`
  takes X off the site (its page, its place in the listings, the sitemap, the feeds and the public data) and sends every address X has ever been served at,
  whatever its type folder, to Y's page with a permanent redirect, its Markdown twin to Y's twin. The redirects are made by the projection from what it
  remembers of X and from Y's current page, so they go straight to Y's final address and follow it when Y is renamed. Retiring uses the existing `retired`
  stage; every version of X is kept and `--undo` brings X back. The command writes unless `--dry-run`, which writes nothing.

  Background:
    Given a site with an article "a-face-match", a post "detroit-police" and an article "a-computer-picked", all published

  Scenario: Retiring an article redirects its address, and its Markdown twin, to the target
    When the article "a-face-match" is retired with a redirect to "a-computer-picked"
    Then the page "/articles/a-face-match/" is gone
    And the address "/articles/a-face-match/" redirects to "/articles/a-computer-picked/"
    And the address "/articles/a-face-match" redirects to "/articles/a-computer-picked/"
    And the address "/articles/a-face-match/index.md" redirects to "/articles/a-computer-picked/index.md"
    And the story "a-face-match" is in the retired stage and every version of it is still saved

  Scenario: Retiring a post redirects it to an article in another type folder
    When the post "detroit-police" is retired with a redirect to "a-computer-picked"
    Then the page "/posts/detroit-police/" is gone
    And the address "/posts/detroit-police/" redirects to "/articles/a-computer-picked/"
    And the address "/posts/detroit-police/index.md" redirects to "/articles/a-computer-picked/index.md"

  Scenario: A retired Story leaves the listings, the sitemap and the feeds
    When the article "a-face-match" is retired with a redirect to "a-computer-picked"
    Then "a-face-match" is not listed in the home page, the archive, the sitemap or the feeds
    And "a-computer-picked" is still listed in the sitemap

  Scenario: Only the pages that changed are purged, and the command prints exactly which
    When the article "a-face-match" is retired with a redirect to "a-computer-picked"
    Then the command printed each purged path and fewer than 26 of them
    And no path is a wildcard

  Scenario: Every address the Story has been served at is redirected, including old slugs and a former type folder
    Given the post "detroit-police" was an article under "/articles/detroit-police/" before it became a post
    And the post "detroit-police" was renamed to "detroit-police-agree-to-limits"
    When the post "detroit-police-agree-to-limits" is retired with a redirect to "a-computer-picked"
    Then the address "/posts/detroit-police-agree-to-limits/" redirects to "/articles/a-computer-picked/"
    And the address "/posts/detroit-police/" redirects to "/articles/a-computer-picked/"
    And the address "/articles/detroit-police/" redirects to "/articles/a-computer-picked/"

  Scenario: When the target is renamed the redirects follow it and never form a chain
    Given the article "a-face-match" is retired with a redirect to "a-computer-picked"
    When the article "a-computer-picked" is renamed to "is-that-proof"
    Then the address "/articles/a-face-match/" redirects to "/articles/is-that-proof/"
    And the address "/articles/a-computer-picked/" redirects to "/articles/is-that-proof/"
    And no redirect points at another redirect

  Scenario: A projection of everything and a reconcile find nothing left to change
    Given the article "a-face-match" is retired with a redirect to "a-computer-picked"
    Then a projection of everything writes no redirect and a reconcile finds none missing

  Scenario: Retiring a Story that is not live still records where it goes
    Given an article "a-draft" that was never published
    When the article "a-draft" is retired with a redirect to "a-computer-picked"
    Then the story "a-draft" is in the retired stage and every version of it is still saved
    And the address "/articles/a-draft/" does not redirect

  Scenario: A target that is not published is refused
    Given an article "a-draft" that was never published
    When the article "a-face-match" is retired with a redirect to "a-draft"
    Then the retirement is refused saying "is not published"
    And the story "a-face-match" is still live

  Scenario: A target that does not exist is refused
    When the article "a-face-match" is retired with a redirect to "nothing-here"
    Then the retirement is refused saying "No story found"
    And the story "a-face-match" is still live

  Scenario: A Story cannot be redirected to itself
    When the article "a-face-match" is retired with a redirect to "a-face-match"
    Then the retirement is refused saying "cannot redirect to itself"
    And the story "a-face-match" is still live

  Scenario: A target that is itself retired is refused, so there is never a chain
    Given the article "a-face-match" is retired with a redirect to "a-computer-picked"
    When the post "detroit-police" is retired with a redirect to "a-face-match"
    Then the retirement is refused saying "would be a chain"
    And the story "detroit-police" is still live

  Scenario: A Story other Stories redirect to cannot be retired, so there is never a loop
    Given the article "a-face-match" is retired with a redirect to "a-computer-picked"
    When the article "a-computer-picked" is retired with a redirect to "detroit-police"
    Then the retirement is refused saying "already redirect"
    And the story "a-computer-picked" is still live

  Scenario: A Story that is already retired is refused
    Given the article "a-face-match" is retired with a redirect to "a-computer-picked"
    When the article "a-face-match" is retired with a redirect to "detroit-police"
    Then the retirement is refused saying "is already retired"

  Scenario: Only a Story can be retired
    Given a page "about" that is published
    When the article "about" is retired with a redirect to "a-computer-picked"
    Then the retirement is refused saying "is not a Story"

  Scenario: A dry run writes nothing
    When the article "a-face-match" is retired with a redirect to "a-computer-picked" as a dry run
    Then the command printed what it would change
    And the story "a-face-match" is still live
    And no redirect was written and the Story's record is unchanged

  Scenario: A retired Story cannot be published again by accident
    Given the article "a-face-match" is retired with a redirect to "a-computer-picked"
    When someone publishes the story "a-face-match"
    Then the publish is refused and says to undo the retirement

  Scenario: The cross-story boilerplate check ignores a retired Story
    Given the article "a-face-match" shares a long passage with "a-computer-picked"
    And the cross-story check of "a-computer-picked" names "a-face-match"
    When the article "a-face-match" is retired with a redirect to "a-computer-picked"
    Then the cross-story check of "a-computer-picked" names no other story

  Scenario: Undo brings the Story and its page back and removes the redirects
    Given the article "a-face-match" is retired with a redirect to "a-computer-picked"
    When the retirement of "a-face-match" is undone
    Then the story "a-face-match" is live again at "/articles/a-face-match/"
    And the address "/articles/a-face-match/" does not redirect
    And the address "/articles/a-face-match/index.md" does not redirect
    And nothing redirects to "/articles/a-computer-picked/"
    And the newsletter was not told about the republished story

  Scenario: Undoing a Story that is not retired is refused
    When the retirement of "a-face-match" is undone
    Then the retirement is refused saying "nothing to undo"
