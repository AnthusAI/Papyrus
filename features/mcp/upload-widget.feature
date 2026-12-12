Feature: A person adds a picture from the MCP App
  A person who is asked for a picture drops it into the app's upload view. The view takes a slot with the same commands as the command line, sends the bytes straight to the
  slot's address on the site's storage host, and gives the agent the candidate's id. A host that cannot take the upload is told so, with the command line to use instead.
  (PPY-c08b0b; the command that opens the view is not built yet.)

  Scenario: A person uploads a picture and the agent gets its candidate
    Given the upload view is open for a Story's cover
    When the person drops a PNG and gives its credit
    Then the view asks for a slot with the picture's SHA-256, length and type
    And the picture is sent once, to the slot's address, with the headers the slot gave
    And the candidate is recorded from the upload id with the credit
    And the agent is given the candidate id

  Scenario: A picture of our own needs no credit
    Given the upload view is open for a Story's cover
    When the person drops a PNG without a credit
    Then the view asks for the credit before it asks the site for anything
    And ticking that the picture is ours records the candidate with "--ours"

  Scenario: A file that cannot be taken is refused before a slot is asked for
    Given the upload view is open for a Story's cover
    When the person drops a text file, then a picture over 10 MB
    Then each is refused in plain words and the site is asked for nothing

  Scenario: The site's refusals are shown as the site said them
    Given the upload view is open for a Story's cover
    When the site refuses the slot, or the candidate for an expired slot, or storage refuses the picture
    Then the view shows the reason and no candidate is claimed

  Scenario: A host that does not let the app reach storage gets the command line
    Given the upload view is open in a host that blocks the app's request to storage
    When the person uploads a picture
    Then the view says the host did not let it reach the site's storage
    And it gives the "images candidates create --file" command to run on the command line
    And no other route is tried

  Scenario: A host without hashing or a site without the commands gets the command line too
    Given the upload view is open in a host with no way to read the picture
    Then the view says so before it asks the site for anything
    And a site that does not serve the upload commands is told to use the command line

  Scenario: The app makes one network request, and only to the slot's address
    Given the app's page
    Then it holds exactly one request, a PUT to the upload address the site answered with
    And it holds no other way to reach the network
