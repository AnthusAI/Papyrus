Feature: Optional MCP App cards
  A host that supports MCP Apps can present the papyrus tools' Story and Reference results as a conversation
  without giving the embedded view its credentials.

  Scenario: A reader explores a reference and a story
    Given a host with seeded reference and story results
    When it opens the reference card and navigates to a related story
    Then the card shows the records and their provenance as text
    And evidence and the next story step can be requested through the host

  Scenario: A staff member handles a stale reference decision
    Given a host with a seeded reference at revision 3
    When the staff member decides the reference after it has changed
    Then the card reports the stale state and refreshes the reference
    And the card never receives a bearer token

  Scenario: A papyrus result that is neither a Story nor a Reference shows no card
    Given a host with a papyrus result that holds only text
    Then the card draws nothing

  Scenario: The card changes a record only through papyrus_write with the command's words
    Given a host with a seeded reference at revision 3
    When the staff member accepts a reference and rates a story
    Then each change is sent to papyrus_write as the words of its command and never to a named tool

  Scenario: A client does not support apps
    Given a host that cannot display an app
    Then the tool retains its text and structured result

  Scenario: A staff member answers an open review from a Story
    Given a host with a Story and open reviews
    When the staff member answers a review that has changed
    Then the card refreshes the review before allowing another answer
    And publish gates and reviews without a revision have no answer controls

  Scenario: The App may send a picture to the site's storage host and nowhere else
    Given a site whose pictures are stored in its own storage bucket
    When a host that supports Apps reads the app's description from the site
    Then the view may connect to the one storage host the upload slots are on
    And the view may load nothing from outside
    And a wider or malformed host is never served
    And a site that names no storage host lets the view connect nowhere
