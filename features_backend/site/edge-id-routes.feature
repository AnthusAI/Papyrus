Feature: The edge serves a Story at its id address whatever the slug says
  A site that sets urls.storyAddress to "id" publishes each Story page at /<type base>/<id>/,
  where the id is eight lowercase hex characters, and the address people see is
  /<type base>/<id>/<slug>/. The id selects the Story and the slug is decorative, so a link
  whose slug is stale, shortened or invented still opens the Story. The edge function
  (amplify/publication/redirect-and-index.js) does this before any file lookup: first the
  redirect store on the address as requested (old addresses redirect first), then the id route,
  then the store again on the id address (a retired Story redirects for any slug), then the
  pattern rules, the index document and Markdown negotiation. A path is an id address by shape:
  a segment of exactly eight lowercase hex characters followed by exactly one more segment, so
  a language prefix and translated section names need no setting. A site without the flag
  routes exactly as before. A redirect-store key longer than 512 bytes is written and looked up
  as "h:" and the SHA-256 hex of the path. The Python twin (papyrus_content.edge_routes) used by
  the local preview must answer as the function does.

  Background:
    Given a site that publishes Markdown twins in directory style

  Scenario: Any slug after the id serves the id page
    Given the edge serves Story addresses by id
    When a reader requests "/articles/0a1b2c3d/a-title-that-was-later-changed/"
    Then the edge serves "/articles/0a1b2c3d/index.html"
    And the Python twin answers the same

  Scenario: The id alone serves the id page
    Given the edge serves Story addresses by id
    When a reader requests "/articles/0a1b2c3d/"
    Then the edge serves "/articles/0a1b2c3d/index.html"

  Scenario: A client that prefers Markdown gets the id page's Markdown twin
    Given the edge serves Story addresses by id
    When an agent requests "/articles/0a1b2c3d/any-slug/" asking for Markdown
    Then the edge serves "/articles/0a1b2c3d/index.md"
    And the Python twin answers the same

  Scenario Outline: The file forms of a slug address serve the id page
    Given the edge serves Story addresses by id
    When a reader requests "<requested>"
    Then the edge serves "<served>"
    And the Python twin answers the same

    Examples:
      | requested                                  | served                          |
      | /articles/0a1b2c3d/any-slug/index.html     | /articles/0a1b2c3d/index.html   |
      | /articles/0a1b2c3d/any-slug/index.md       | /articles/0a1b2c3d/index.md     |
      | /articles/0a1b2c3d/any-slug.md             | /articles/0a1b2c3d/index.md     |
      | /articles/0a1b2c3d/index.md                | /articles/0a1b2c3d/index.md     |

  Scenario: A translated section under a language prefix is matched by shape
    Given the edge serves Story addresses by id
    When a reader requests "/es/articulos/0a1b2c3d/otro-titulo/"
    Then the edge serves "/es/articulos/0a1b2c3d/index.html"

  Scenario Outline: A path that is not an id address is left alone
    Given the edge serves Story addresses by id
    When a reader requests "<requested>"
    Then the edge serves "<served>"

    Examples:
      | requested                     | served                              |
      | /articles/hello/              | /articles/hello/index.html          |
      | /articles/0A1B2C3D/x/         | /articles/0A1B2C3D/x/index.html     |
      | /articles/0a1b2c3/x/          | /articles/0a1b2c3/x/index.html      |
      | /articles/0a1b2c3d/a/b/       | /articles/0a1b2c3d/a/b/index.html   |

  Scenario: A retired id redirects for any slug
    Given the edge serves Story addresses by id
    And the edge store holds "/articles/0a1b2c3d/" for "/articles/ffffffff/merged/"
    When a reader requests "/articles/0a1b2c3d/whatever-it-was-called/"
    Then the edge redirects permanently to "/articles/ffffffff/merged/"
    And the Python twin answers the same

  Scenario: An old address redirects before the id route
    Given the edge serves Story addresses by id
    And the edge store holds "/old-post/" for "/articles/0a1b2c3d/new-post/"
    And the edge store holds "/articles/0a1b2c3d/old-slug/" for "/articles/zzzzzzzz/elsewhere/"
    And the edge store holds "/articles/0a1b2c3d/" for "/articles/ffffffff/merged/"
    When a reader requests "/old-post/"
    Then the edge redirects permanently to "/articles/0a1b2c3d/new-post/"
    When a reader requests "/articles/0a1b2c3d/old-slug/"
    Then the edge redirects permanently to "/articles/zzzzzzzz/elsewhere/"

  Scenario: A missing trailing slash still redirects to the slash address
    Given the edge serves Story addresses by id
    When a reader requests "/articles/0a1b2c3d/any-slug"
    Then the edge redirects permanently to "/articles/0a1b2c3d/any-slug/"

  Scenario: A site without the flag behaves exactly as before
    Given the edge does not serve Story addresses by id
    And the edge store holds "/articles/0a1b2c3d/" for "/articles/ffffffff/merged/"
    When a reader requests "/articles/0a1b2c3d/any-slug/"
    Then the edge serves "/articles/0a1b2c3d/any-slug/index.html"
    When a reader requests "/articles/0a1b2c3d/any-slug.md"
    Then the edge serves "/articles/0a1b2c3d/any-slug/index.md"
    And the Python twin answers the same

  Scenario: A redirect for a path longer than 512 bytes is stored hashed and found by the edge
    Given the edge does not serve Story addresses by id
    When the redirect writer saves a redirect for a path of 600 characters to "/articles/short/"
    Then the store key written is "h:" and 64 hex characters, never the path
    And the edge redirects that path permanently to "/articles/short/"
    And the edge store key for a short path is the path itself
