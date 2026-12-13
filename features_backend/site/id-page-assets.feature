Feature: A Story page of an id site names its pictures by root-absolute URLs
  A site that sets urls.storyAddress to "id" stores each Story once, at <base>/<id>/index.html, and serves it at every
  /<base>/<id>/<slug>/ and at /<base>/<id>/ (the edge rewrites to the stored page and never redirects). A browser resolves a
  relative URL from the address the reader sees, which is one level deeper than the stored key, so a picture named relative to
  the stored key would not load. A Story page of an id site therefore writes the URL of every picture, every responsive
  source and every dark variant from the site root, and the same page loads the same pictures at whichever of its addresses
  it is read. A site that does not address its Stories by id is unchanged.

  Scenario: No URL of an id Story page is relative
    Given an id site with a story "hello" holding a light and dark chart, a lone picture and a Markdown picture
    When the id site is projected with the local command
    Then the id story page has no relative URL

  Scenario: Every picture loads from each address the page is served at
    Given an id site with a story "hello" holding a light and dark chart, a lone picture and a Markdown picture
    When the id site is projected with the local command
    Then every picture URL of the id story page is a file of the output when read from "/articles/<id>/hello/"
    And every picture URL of the id story page is a file of the output when read from "/articles/<id>/"
