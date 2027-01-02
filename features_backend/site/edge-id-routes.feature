Feature: The viewer-request function routes a Story's slug address to its id page
  A site that sets urls.storyAddress to "id" publishes each Story page at /<type base>/<id>/, where the id is eight lowercase hex characters, and the
  address people see is /<type base>/<id>/<slug>/. The id selects the Story and the slug is decorative. The viewer-request CloudFront Function
  (amplify/publication/redirect-and-index.js) rewrites `<base>/<id>/<one segment>/` and its index.html, index.md and `<slug>.md` forms to the id's page
  before the index document (Ryan, 2026-12-10: keep the existing viewer function and make it correct; no Lambda@Edge). It is a rewrite, never a
  redirect, and it keeps no redirect store and looks nothing up: Papyrus implements no redirect mechanism, so a retired Story's address and an old
  slug-shaped address of a moved Story are plain paths that the object store answers with not found. papyrus_content.edge_routes is its twin, and both
  run the golden cases in features_backend/fixtures/edge-routes-golden.json.

  Background:
    Given a site addressed by id that publishes Markdown twins in directory style

  Scenario: Any slug after the id serves the id page
    When a reader requests "/articles/0a1b2c3d/a-title-that-was-later-changed/"
    Then the edge serves "/articles/0a1b2c3d/index.html"
    And the edge answers with no redirect
    And the Python twin answers the same
    When a reader requests "/articles/0a1b2c3d/a-new-title/"
    Then the edge serves "/articles/0a1b2c3d/index.html"
    And the Python twin answers the same

  Scenario: A client that prefers Markdown gets the id twin at a slug address
    When an agent requests "/articles/0a1b2c3d/any-slug/" asking for Markdown
    Then the edge serves "/articles/0a1b2c3d/index.md"
    And the Python twin answers the same

  Scenario Outline: The id address and the file forms of a slug address serve the id page
    When a reader requests "<requested>"
    Then the edge serves "<served>"
    And the Python twin answers the same

    Examples:
      | requested                                  | served                            |
      | /articles/0a1b2c3d/                        | /articles/0a1b2c3d/index.html     |
      | /articles/0a1b2c3d/any-slug/index.html     | /articles/0a1b2c3d/index.html     |
      | /articles/0a1b2c3d/any-slug/index.md       | /articles/0a1b2c3d/index.md       |
      | /articles/0a1b2c3d/any-slug.md             | /articles/0a1b2c3d/index.md       |
      | /articles/0a1b2c3d/index.md                | /articles/0a1b2c3d/index.md       |
      | /es/articulos/0a1b2c3d/otro-titulo/        | /es/articulos/0a1b2c3d/index.html |

  Scenario Outline: A path that is not an id address is served as it is
    When a reader requests "<requested>"
    Then the edge serves "<served>"
    And the Python twin answers the same

    Examples:
      | requested                     | served                              |
      | /articles/hello/              | /articles/hello/index.html          |
      | /articles/0A1B2C3D/x/         | /articles/0A1B2C3D/x/index.html     |
      | /articles/0a1b2c3/x/          | /articles/0a1b2c3/x/index.html      |
      | /articles/0a1b2c3d/a/b/       | /articles/0a1b2c3d/a/b/index.html   |
      | /articles/page/12345678/      | /articles/page/12345678/index.html  |

  Scenario: A site addressed by slug leaves a slug address after an id as a plain path
    Given the site is addressed by slug
    When a reader requests "/articles/0a1b2c3d/a-title-that-was-later-changed/"
    Then the edge serves "/articles/0a1b2c3d/a-title-that-was-later-changed/index.html"
    And the Python twin answers the same

  Scenario: A retired Story's address is not found, never redirected
    When a reader requests "/articles/ffffffff/whatever-it-was-called/"
    Then the edge serves "/articles/ffffffff/index.html"
    And the edge answers with no redirect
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

  Scenario: The edge function keeps no redirect store and looks nothing up
    Then the edge function source has no KeyValueStore, no store lookup and no hashing

  Scenario: A missing trailing slash still redirects to the slash address
    When a reader requests "/articles/0a1b2c3d/any-slug"
    Then the edge redirects permanently to "/articles/0a1b2c3d/any-slug/"
    And the Python twin answers the same

  Scenario: The function stays within the CloudFront Functions size limit with every feature on
    Then the deployed function with the id route, Markdown negotiation, directory twins and the www redirect is under 10 KB
