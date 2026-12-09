Feature: The viewer-request function does no id route; the id route is plain routing for the origin-request step
  A site that sets urls.storyAddress to "id" publishes each Story page at /<type base>/<id>/, where the id is eight lowercase hex characters, and the
  address people see is /<type base>/<id>/<slug>/. The id selects the Story and the slug is decorative. That rewrite (`<base>/<id>/<one segment>/` and
  its index.html, index.md and `<slug>.md` forms to `<base>/<id>/`) is not done by the per-request viewer function
  (amplify/publication/redirect-and-index.js): that function only does the www redirect, the trailing-slash and configured pattern rules, the
  index-document rewrite and the Markdown twin and negotiation. It keeps no redirect store and looks nothing up: Papyrus implements no redirect
  mechanism, so a retired Story's address and an old slug-shaped address of a moved Story are plain paths that the object store answers with not
  found. The id route lives in papyrus_content.edge_routes as plain routing (no store) for the local preview and for the origin-request function that
  will run it on cache misses only; it is specified here through that module and the golden cases in features_backend/fixtures/edge-routes-golden.json.

  Background:
    Given a site that publishes Markdown twins in directory style

  Scenario: The viewer function leaves a slug address after an id as a plain path
    When a reader requests "/articles/0a1b2c3d/a-title-that-was-later-changed/"
    Then the edge serves "/articles/0a1b2c3d/a-title-that-was-later-changed/index.html"
    And the edge answers with no redirect
    And the Python twin answers the same

  Scenario: A client that prefers Markdown still gets the twin by negotiation
    When an agent requests "/articles/hello/" asking for Markdown
    Then the edge serves "/articles/hello/index.md"
    And the Python twin answers the same

  Scenario: Any slug after the id is routed to the id page by the origin-request routing
    When the origin-request routing is asked for "/articles/0a1b2c3d/a-title-that-was-later-changed/"
    Then it serves "/articles/0a1b2c3d/index.html"

  Scenario Outline: The file forms of a slug address are routed to the id page
    When the origin-request routing is asked for "<requested>"
    Then it serves "<served>"

    Examples:
      | requested                                  | served                          |
      | /articles/0a1b2c3d/                        | /articles/0a1b2c3d/index.html   |
      | /articles/0a1b2c3d/any-slug/index.html     | /articles/0a1b2c3d/index.html   |
      | /articles/0a1b2c3d/any-slug/index.md       | /articles/0a1b2c3d/index.md     |
      | /articles/0a1b2c3d/any-slug.md             | /articles/0a1b2c3d/index.md     |
      | /articles/0a1b2c3d/index.md                | /articles/0a1b2c3d/index.md     |
      | /es/articulos/0a1b2c3d/otro-titulo/        | /es/articulos/0a1b2c3d/index.html |

  Scenario Outline: A path that is not an id address is left alone by the origin-request routing
    When the origin-request routing is asked for "<requested>"
    Then it serves "<served>"

    Examples:
      | requested                     | served                              |
      | /articles/hello/              | /articles/hello/index.html          |
      | /articles/0A1B2C3D/x/         | /articles/0A1B2C3D/x/index.html     |
      | /articles/0a1b2c3/x/          | /articles/0a1b2c3/x/index.html      |
      | /articles/0a1b2c3d/a/b/       | /articles/0a1b2c3d/a/b/index.html   |

  Scenario: A retired Story's address is not found, never redirected
    When a reader requests "/articles/ffffffff/whatever-it-was-called/"
    Then the edge answers with no redirect
    And the Python twin answers the same

  Scenario: An old slug-shaped address of a moved Story is not found, never redirected
    When a reader requests "/old-post/"
    Then the edge serves "/old-post/index.html"
    And the edge answers with no redirect
    When a reader requests "/articles/old-post/"
    Then the edge serves "/articles/old-post/index.html"
    And the edge answers with no redirect

  Scenario: A path of any length is served as a plain path
    When a reader requests a path of 600 characters
    Then the edge answers with no redirect
    And the Python twin answers the same

  Scenario: The edge function keeps no redirect store and no id route
    Then the edge function source has no KeyValueStore, no store lookup and no hashing
    And the edge function source has no id route

  Scenario: A missing trailing slash still redirects to the slash address
    When a reader requests "/articles/0a1b2c3d/any-slug"
    Then the edge redirects permanently to "/articles/0a1b2c3d/any-slug/"
    And the Python twin answers the same
