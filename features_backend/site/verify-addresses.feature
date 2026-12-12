Feature: Check that every Story is served at its id address
  papyrus system pages verify-addresses --site-url URL reads the site's sitemap and, for every Story at an id address (/<base>/<id>/<slug>/), fetches
  that address, the bare id address and the id with a slug no Story has. Each must answer 200 itself, carry one papyrus-source-version marker and name the
  sitemap's address as canonical: one page, many addresses, one canonical. A Story published before the site switched to id addresses keeps a real page at
  its frozen slug-only address (Ryan, 2026-12-11), so each of those must also answer 200 itself with the id page's marker and a canonical link to the id
  address. Any other old address answers not found by design: Papyrus keeps no redirect. It reads only, so it runs the same on a local preview.

  Scenario: Every Story of a site addressed by id passes
    Given a site addressed by id with the Stories "articles/0a1b2c3d" slug "the-first" and "es/articulos/0a1b2c3d" slug "el-primero"
    When the addresses are verified
    Then 2 Stories are checked and none fails
    And each Story was fetched at its sitemap address, its id address and the id with another slug

  Scenario: A redirect at any address of a Story is a failure
    Given a site addressed by id with the Stories "articles/0a1b2c3d" slug "the-first" and "es/articulos/0a1b2c3d" slug "el-primero"
    And the site redirects "/articles/0a1b2c3d/" with status 301
    When the addresses are verified
    Then the Story "/articles/0a1b2c3d/the-first/" fails because "/articles/0a1b2c3d/ answered 301"

  Scenario: A page whose canonical link names an older slug is a failure
    Given a site addressed by id with the Stories "articles/0a1b2c3d" slug "the-first" and "es/articulos/0a1b2c3d" slug "el-primero"
    And the stored page "articles/0a1b2c3d" names "/articles/0a1b2c3d/an-old-slug/" as canonical
    When the addresses are verified
    Then the Story "/articles/0a1b2c3d/the-first/" fails because "names https://news.example/articles/0a1b2c3d/an-old-slug/ as canonical"

  Scenario: A Story's frozen pre-switch address passes when it serves the id page itself
    Given a site addressed by id with the Stories "articles/0a1b2c3d" slug "the-first" and "es/articulos/0a1b2c3d" slug "el-primero"
    And the Story "articles/0a1b2c3d" kept its pre-switch page at "articles/the-first"
    When the addresses are verified with the pre-switch addresses
    Then 2 Stories are checked and none fails
    And 1 pre-switch address is checked and none fails

  Scenario: A pre-switch address that is missing, redirects, or is another version is a failure
    Given a site addressed by id with the Stories "articles/0a1b2c3d" slug "the-first" and "es/articulos/0a1b2c3d" slug "el-primero"
    And the Story "articles/0a1b2c3d" kept its pre-switch page at "articles/the-first"
    And the pre-switch page "articles/the-first" carries version 2
    When the addresses are verified with the pre-switch addresses
    Then the pre-switch address "/articles/the-first/" fails because "not the id page's 3"
    Given the site redirects "/articles/the-first/" with status 301
    When the addresses are verified with the pre-switch addresses
    Then the pre-switch address "/articles/the-first/" fails because "/articles/the-first/ answered 301"

  Scenario: Without a list of pre-switch addresses the check says it skipped them
    Given a site addressed by id with the Stories "articles/0a1b2c3d" slug "the-first" and "es/articulos/0a1b2c3d" slug "el-primero"
    When the addresses are verified without a list of pre-switch addresses
    Then 2 Stories are checked and none fails
    And the report says the pre-switch check was skipped

  Scenario: A site that addresses its Stories by slug has nothing to verify and says so
    Given a site addressed by slug with the Story "articles/the-first"
    When the addresses are verified
    Then 0 Stories are checked and the check fails saying the site does not address its Stories by id

  Scenario: The command takes the site's address and writes nothing
    Then the verb "system pages verify-addresses" reads only, runs before the site checks and requires --site-url
