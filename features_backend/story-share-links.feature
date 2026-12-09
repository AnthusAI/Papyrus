Feature: Share a Story by URL
  An editor shows a Story in progress, in the website's real public layout and clearly labelled DRAFT. The editor makes a link and chooses who can open it, what it
  shows and how long it lasts (7, 30 or 90 days, 30 unless chosen; never forever). A link for anyone with the link is published to the site the way a Story is: the content-actions
  function, under the projection lease, draws the real page with the DRAFT shell and writes it to a reserved folder, drafts/<token>/, with its own copies of its pictures. There is no
  server at view time, so the 256-bit token is the name of the folder and every object is no-store. A link for signed-in people stores nothing on the site: the newsroom draws the
  page for a signed-in editor or admin. The projector never treats the reserved folder as its own, so a reconcile cannot break a link and no listing, feed, sitemap, search index
  or Markdown twin can mention a draft. A link ends when it is revoked, expires, or its Story is published or spiked, and its page is then removed from the site and the edge
  told. A link that follows the current version is drawn again when a new version is saved, without holding up the save; if that fails the link shows why and keeps its old page.
  These scenarios run the real code against an in-memory data API, an in-memory S3 and a fixture site.

  Background:
    Given a site with a published Story, an editor and a bucket
    And a draft Story "Lower fords" that is not published

  Scenario: A link for anyone is a static page in the reserved drafts folder, labelled DRAFT
    When the editor shares the draft with anyone with the link
    Then the site's bucket holds the page only under drafts/<token>/ and every object is no-store
    And the page is the site's own public layout with the draft's text and links of the site's own
    And the page carries a DRAFT band with an icon and the word DRAFT and the title starts with "DRAFT: "
    And the page asks not to be indexed and has no canonical address, analytics or consent banner
    And nothing was written outside that folder

  Scenario: A link for signed-in people stores nothing on the site and opens only for editors and admins
    When the editor shares the draft with only people signed in to the newsroom
    Then the site's bucket was not written to
    And a signed-in editor is shown the draft in the public layout
    And a stranger, a guest and a signed-in reader without editor rights are all told the link is not available

  Scenario: The current version is drawn again after a save and a pinned version stays put
    Given the editor shares the current version, and also shares version 1 only
    When the editor saves a second version and the site draws the links again
    Then the page for the current version shows the second version
    And the page for version 1 still shows the first version only

  Scenario: A failed redraw is visible, keeps the old page and is tried again
    Given the editor shares the draft with anyone with the link
    When a new version is saved and the redraw fails
    Then the save was not held up and the link shows why it could not be updated
    And the old page is still on the site
    When the next sweep runs after the problem is fixed
    Then the page shows the new version and the error is cleared

  Scenario: Expiry is a choice of 7, 30 or 90 days and never is not on offer
    When the editor makes links lasting 7, 30 and 90 days
    Then each link ends exactly that many days after it was made
    And a link with no expiry choice lasts 30 days
    And a link that lasts 365 days or forever is refused

  Scenario: The sweep removes an expired page at the first sweep after the deadline
    Given the editor shares the draft with anyone with the link for 7 days
    When a sweep runs one minute before the deadline
    Then the page is still there
    When a sweep runs at the deadline
    Then the page and its pictures are deleted, the edge is told, and the Story's record shows the link ended because it expired

  Scenario: Revoking deletes the page at once and asks the edge to forget it
    Given the editor shares the draft with anyone with the link
    When the editor revokes it
    Then the page and its pictures are deleted from the site and the edge is asked to forget them
    And if the edge cannot be told, the link says the page is being removed and the next sweep finishes it

  Scenario: Publishing or spiking the Story ends its links and the pages go
    Given the editor shares the draft with anyone with the link
    When the Story that was shared is published
    Then its links are ended and the next sweep removes the page
    Given a second draft Story that is shared with anyone with the link
    When the second Story is spiked
    Then its link is ended and the next sweep removes the page

  Scenario: Pictures are copied into the drafts folder and nothing points at shared paths
    Given the draft has an uploaded picture and a rendition on the site
    When the editor shares the draft with anyone with the link
    Then both pictures are copies under the draft's own folder and the page names only those copies
    And the media store and the site's own rendition were only read

  Scenario: The projector never treats the drafts folder as its own
    Given the editor shares the draft with anyone with the link and the page is in the site store
    When the site is reconciled and projected again
    Then the draft page is still there and no listing, feed, sitemap, search index or Markdown twin mentions it
    And no folder listing page exists

  Scenario: Only editors and admins can make, list or revoke links
    When a reader without editor rights tries to share the draft
    Then it is refused and no link or page exists
    When a stranger with no sign-in tries to list or revoke links
    Then it is refused too

  Scenario: Making and revoking are recorded on the Story, and a static page records no visits
    Given the editor shares the draft with anyone with the link
    When the editor revokes it
    Then the Story's record shows the link was made and revoked
    And the editor's list shows who made the link, who can view, what it shows and when it expires but no count of visits

  Scenario: A site that builds no public pages refuses at creation with the reason
    When an editor shares a draft on a site with no projection
    Then it is refused and the reason is that sharing is not available on this site

  Scenario: The page shows nothing from the newsroom's private working
    Given the draft has an editorial note, a review request, a message and a star rating
    When the editor shares the draft with anyone with the link
    Then none of those appear in the page and none were read to make it

  Scenario: The command line makes, lists and revokes links
    When an editor runs "stories share --story <lineage> --signed-in --expires 7 --version 2" while signed in
    Then the newsroom is asked for a signed-in link on version 2 lasting 7 days and the URL is printed
    When an editor runs "stories share --story <lineage> --expires 365"
    Then the command is refused before the newsroom is asked
    When an editor runs "stories share --story <lineage> --dry-run"
    Then the newsroom is not asked
