Feature: A site behind the shared edge knows its own public address
  A site that serves its pages through the shared edge has no distribution of its own in its backend, so nothing there used to name the host the
  pages are served from. The functions that need the public address (the draft preview, the page refresh check, the publish stages, the pages' own links)
  found no address, and the draft preview answered that the site has no public address. The site already declares the one origin that is its own in
  its projection settings as the production address. The backend now gives that origin to the functions as the site's public address when the site is
  behind the shared edge, and to the MCP app as a place its draft preview may load stylesheets and fonts from. A site with a distribution of its own
  keeps naming the host of that distribution.

  Scenario: A site behind the shared edge gets the origin it declares
    Given a site behind the shared edge that declares the production address "https://news.example.org/"
    When the site's publication is synthesized
    Then the functions get the public address "https://news.example.org"
    And the MCP app may load the draft preview's stylesheets from "https://news.example.org"

  Scenario: A site behind the shared edge that declares no address is left as it was
    Given a site behind the shared edge that declares no production address
    When the site's publication is synthesized
    Then the functions get no public address

  Scenario: A site with a distribution of its own keeps the host of that distribution
    Given a site with a distribution of its own for the host "docs.example.org" that declares the production address "https://news.example.org"
    When the site's publication is synthesized
    Then the functions get the public address "https://docs.example.org"

  Scenario Outline: A declared address that is not a plain https origin stops the deploy
    Given a site behind the shared edge that declares the production address "<address>"
    When the site's publication is synthesized
    Then the synth stops and says the production address must be an https origin

    Examples:
      | address                  |
      | http://news.example.org  |
      | https://example.org/path |
