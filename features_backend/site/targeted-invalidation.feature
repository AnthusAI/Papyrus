Feature: Publishing purges the pages it wrote with a few paths, by default
  Every site invalidates in "targeted" mode unless its settings say otherwise,
  so that no site pays for a purge of the whole site. Publishing or saving one
  story purges the pages that publish wrote, each under both of its addresses
  and with its Markdown twin, and the story's own pages come before the index
  pages that list it. CloudFront bills a wildcard path as one path, so two or
  more paths in one directory are purged as that directory's wildcard
  (PPY-a5b91c): a wildcard covers every page it replaces, so no page is left
  stale. The purge never becomes a purge of the whole site ("/*"), and paths in
  the site root are always listed exactly. The number of paths in one call is
  capped by the site's setting; to fit, wildcards widen to their parent
  directory, up to a first-level section such as "/articles/*". Only when the
  root paths and first-level sections alone are over the cap are the rest named
  in the result, and the write is still reported as a success. A deploy, a
  whole-site render and the follow-up render of other pages never purge. A site
  can switch the purge off, or explicitly ask for the old behaviour of purging
  the whole site with one wildcard, which is discouraged. Whether the purge
  worked is its own outcome, never confused with whether the page was written.

  Scenario: Publishing one story purges every page it wrote
    Given a site that has not set the cache invalidation
    When one story is published with a new version
    Then every path of the pages that publish wrote is covered by a purged path
    And no purged path is the whole site
    And the publish reports the pages written and the paths purged as separate outcomes

  Scenario: A story's page, its twin and its other address are one wildcard
    Given a site that has not set the cache invalidation
    When a publish writes the story page "articles/hello/index.html" and its twin
    Then the edge was asked to purge exactly "/articles/hello/*"

  Scenario: A publish that changes 200 Story pages under one prefix purges it with one wildcard
    Given a site that has not set the cache invalidation
    When a publish writes 200 pages under "articles/"
    Then the edge was asked to purge exactly "/articles/*"
    And the publish names no paths that were not purged

  Scenario: Pages in the site root are listed exactly, never as a wildcard of the whole site
    Given a site that has not set the cache invalidation
    When a publish writes the home page and "llms-full.txt"
    Then the edge was asked to purge exactly "/index.html", "/", "/index.md" and "/llms-full.txt"

  Scenario: The number of paths in one call is bounded
    Given a site that opted in to targeted invalidation with a cap of 3 paths
    When a publish writes 40 pages, each in its own first-level section
    Then the edge was asked to purge 3 paths
    And no purged path is the whole site
    And the publish names the paths that were not purged
    And the pages are reported as written, not as a failed write

  Scenario: The story's own pages are purged first
    Given a site that has not set the cache invalidation
    When a publish writes the story page and 40 listing pages in other sections
    Then the first path purged covers the story page and its twin

  Scenario: A site that asks for the old behaviour purges the whole site with one wildcard
    Given a site that set the cache invalidation to "all"
    When a publish writes 40 pages
    Then the edge was asked to purge the whole site with one wildcard

  Scenario: A deploy does not purge by default
    Given a site that has not set the cache invalidation
    When the site is rendered by a deploy
    Then the edge was not asked to purge anything

  Scenario: A whole-site render does not purge by default
    Given a site that has not set the cache invalidation
    When the whole site is rendered
    Then the edge was not asked to purge anything
