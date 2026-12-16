Feature: Publishing through the content actions projects the site
  On a site with an s3-projection publication, publishing, saving a live item
  and unpublishing write the site inside the mutation. A projection failure
  never fails the save: the response says the item is not live and the failure
  is queued for repair.

  A page is cached at the edge for 300 seconds, which a forum cannot live with. A site that names live prefixes
  (publication.cache.livePrefixes, such as "conversations/") has every page and Markdown twin under them stored with a
  lifetime of a few seconds (liveSMaxAgeSeconds, 5 by default) and no stale-while-revalidate, so the edge never shows a
  page once more after it expired. Nothing needs to be purged for it.

  Scenario: Publishing writes the item page and reports where it is live
    Given a content actions backend with an s3-projection publication
    When the editor publishes a new article
    Then the publish response succeeds
    And the publish response says the item is live at "https://site.example/articles/hello.html"
    And the site bucket holds "articles/hello.html" with the published version
    And the edge distribution was invalidated for "/articles/hello.html"

  Scenario: Saving a live item projects the new version
    Given a content actions backend with an s3-projection publication
    And the editor publishes a new article
    When the editor saves the live article with a new body
    Then the site bucket page "articles/hello.html" contains "A new body."
    And the save response says the item is live

  Scenario: Saving a draft does not project
    Given a content actions backend with an s3-projection publication
    When the editor saves a draft article
    Then the site bucket holds no pages

  Scenario: Unpublishing deletes the page
    Given a content actions backend with an s3-projection publication
    And the editor publishes a new article
    When the editor unpublishes the article
    Then the site bucket no longer holds "articles/hello.html"

  Scenario: A projection failure does not fail the publish and is retried once, asynchronously
    Given a content actions backend with an s3-projection publication whose bucket rejects writes
    When the editor publishes a new article
    Then the publish response succeeds
    And the publish response says the item is not live
    And one asynchronous retry of the projection was scheduled for the item
    And nothing was queued on the projection dead letter queue
    And a published item exists

  Scenario: The scheduled retry repairs the page once the cause is gone
    Given a content actions backend with an s3-projection publication whose bucket rejects writes
    And the editor publishes a new article
    When the scheduled projection task runs with a working bucket
    Then the projection task succeeds
    And the site bucket holds "articles/hello.html" with the published version

  Scenario: A retry that fails again raises, so the event goes to the dead letter queue
    Given a content actions backend with an s3-projection publication whose bucket rejects writes
    And the editor publishes a new article
    When the scheduled projection task runs while the bucket still rejects writes
    Then the projection task raises so that Lambda retries it and then dead letters it

  Scenario: A change to what every page links to schedules the follow-up for the other item pages
    Given a content actions backend with an s3-projection publication
    When the editor publishes a new article
    Then the projection task for the other item pages was scheduled

  Scenario: Pages are cached briefly at the edge and the stale window is bounded
    Given a content actions backend with an s3-projection publication
    When the editor publishes a new article
    Then the page "articles/hello.html" is cached at the edge for 300 seconds with stale-while-revalidate

  Scenario: Switching invalidation off shortens the edge lifetime instead
    Given a content actions backend with an s3-projection publication
    And edge invalidation is switched off for the site
    When the editor publishes a new article
    Then the page "articles/hello.html" is cached at the edge for 60 seconds with stale-while-revalidate
    And the edge distribution was not invalidated

  Scenario: Live pages, such as a forum, are cached for seconds and never served stale
    Given a content actions backend with an s3-projection publication
    And the site names the live prefix "conversations/"
    When the projection writes the pages "conversations/index.html" and "tools/index.html"
    Then the page "conversations/index.html" is cached at the edge for 5 seconds and is never served stale
    And the page "tools/index.html" is cached at the edge for 300 seconds with stale-while-revalidate

  Scenario: The live lifetime is the site's to set and covers every page under the prefix
    Given a content actions backend with an s3-projection publication
    And the site names the live prefix "conversations/"
    And the site sets the live lifetime to 2 seconds
    When the projection writes the pages "conversations/0123456789ab/index.html" and "conversations/index.md"
    Then the page "conversations/0123456789ab/index.html" is cached at the edge for 2 seconds and is never served stale
    And the page "conversations/index.md" is cached at the edge for 2 seconds and is never served stale

  Scenario: A failed purge leaves the page live and is retried on its own
    Given a content actions backend with an s3-projection publication
    And the edge distribution rejects invalidations
    When the editor publishes a new article
    Then the publish response succeeds
    And the publish response says the item is live but the edge was not purged
    And an asynchronous invalidation of the written pages was scheduled
    When the scheduled invalidation task runs with a working edge
    Then the projection task succeeds
    And the edge distribution was invalidated for "/articles/hello.html"

  Scenario: A backend deploy re-projects every published page
    Given a content actions backend with an s3-projection publication
    And the editor publishes a new article
    And the site bucket page "articles/hello.html" was removed
    When the deploy starts the "all" projection task
    Then the projection task succeeds
    And the site bucket holds "articles/hello.html" with the published version

  Scenario: The 404 page is stored with the headers CloudFront's error path needs
    Given a content actions backend with an s3-projection publication
    When the projection writes the pages "404.html" and "index.html"
    Then the stored page "404.html" has content type "text/html" and no cache header
    And the stored page "index.html" has content type "text/html; charset=utf-8" and a cache header

  Scenario: A backend deploy writes the listings and queues every item page for the build queue
    Given a content actions backend with an s3-projection publication
    And the editor publishes a new article
    And the site bucket page "articles/hello.html" was removed
    When the deploy starts the "deploy-render" projection task
    Then the projection task succeeds
    And the deploy render report says the item "hello" drifted
    And the deploy queued the item-pages pass instead of rendering item pages itself
    When the build queue runs the item-pages pass the deploy queued
    Then the site bucket holds "articles/hello.html" with the published version

  Scenario: A backend deploy reports a page nothing publishes any more and deletes nothing
    Given a content actions backend with an s3-projection publication
    And the editor publishes a new article
    And a stray page "articles/ghost.html" in the site bucket
    When the deploy starts the "deploy-render" projection task
    Then the projection task succeeds
    And the deploy render report says the page "articles/ghost.html" drifted
    And the site bucket still holds "articles/ghost.html"

  Scenario: A backend deploy render that cannot write raises so the deploy fails
    Given a content actions backend with an s3-projection publication whose bucket rejects writes
    When the deploy starts the "deploy-render" projection task expecting failure
    Then the projection task raises so that Lambda retries it and then dead letters it

  Scenario: A site without a publication behaves as before
    Given a content actions backend without a publication
    When the editor publishes a new article
    Then the publish response succeeds
    And the publish response has no projection fields

  Scenario Outline: A queued tenant publish reports the same id address as the public files
    Given a tenant publication using stable story addresses and Markdown twins
    When the editor queues the first publish of a new article with a "<mode>" id
    Then the queued address and file keys use story id "<public_id>"
    When the queued article build runs
    Then the public bucket holds both files named by the queued publish

    Examples:
      | mode     | public_id |
      | computed | 36cdd316  |
      | pinned   | 0a0b0c0d  |
