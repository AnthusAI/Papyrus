Feature: A signed-in share link in the newsroom app
  A share link for anyone with the link is a static page on the site itself, so the newsroom app serves nothing for it and no guest can call anything for it. A link
  limited to signed-in people is a route inside the newsroom app, /newsroom/share/<token>, behind the normal sign-in: it asks the newsroom's function as the visitor's own session
  and returns the Story in the website's public layout, labelled DRAFT. The function checks the editor or admin group again. Every response of the route carries X-Robots-Tag
  noindex, Cache-Control no-store and Referrer-Policy no-referrer. A link that is unknown, expired, revoked, ended, not for this visitor or malformed is the same plain
  "This link is not available" page with the same status. A visitor with no session is sent to the newsroom's sign-in page for the link and back. The Share a draft dialog offers
  who can open it, what it shows and 7, 30 or 90 days with 30 chosen, never a link that does not expire, and lets an editor copy an active link's address again.
  These scenarios run the real route helpers and client against stand-ins.

  Scenario: Every response of the route carries the three privacy headers
    Given the signed-in share route answers a page, a redirect and a refusal
    When their headers are read
    Then each one says noindex, no-store and no-referrer

  Scenario: Every way a link can fail is one and the same page
    Given the newsroom's function answers unknown, expired, revoked, wrong-viewer, malformed or nothing at all
    When the signed-in share route builds its response
    Then the status, headers and body are identical and say only that the link is not available

  Scenario: A visitor with no session is sent to sign in and back
    Given a visitor with no newsroom session opens a signed-in link
    When the signed-in share route builds its response
    Then the visitor is redirected to the newsroom's sign-in page for that link and no draft is sent

  Scenario: The newsroom serves nothing public for a share link
    Given the newsroom app and its data schema
    When their share routes and operations are read
    Then there is no public share route and no operation a guest can call

  Scenario: The dialog offers 7, 30 and 90 days, never forever, and the address can be copied again
    Given the Share a draft client in the newsroom
    When a link is made, listed and revoked
    Then the newsroom is asked with the chosen expiry, the version only when pinned, the address comes back in the list, and a refusal is shown in its own words
