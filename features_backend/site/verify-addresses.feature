Feature: Check that every Story is served at its id address
  papyrus system pages verify-addresses --site-url URL reads the site's sitemap and, for every Story at an id address (/<base>/<id>/<slug>/), fetches
  that address, the bare id address and the id with a slug no Story has. Each must answer 200 itself, carry one papyrus-source-version marker and name the
  sitemap's address as canonical: one page, many addresses, one canonical (PPY-461dbb, PPY-26ca25). It checks nothing about old slug-only addresses,
  because Papyrus keeps no redirect and they answer not found by design. It reads only and needs no sign-in, so it runs the same on a local preview.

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

  Scenario: A site that addresses its Stories by slug has nothing to verify and says so
    Given a site addressed by slug with the Story "articles/the-first"
    When the addresses are verified
    Then 0 Stories are checked and the check fails saying the site does not address its Stories by id

  Scenario: The command takes the site's address and needs no sign-in
    Then the verb "system pages verify-addresses" reads only, runs before the site checks and requires --site-url
