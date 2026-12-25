Feature: An agent that could not fetch a file asks the person for it
  When an agent cannot fetch a picture (behind a sign-in, on the person's computer, in a chat attachment) it runs files request instead of asking for a workaround. The command
  reads and writes nothing and takes no upload slot. In a host that draws the Papyrus app the result is the upload view; anywhere else the answer is the one line the person
  runs on the command line. Pictures and PDFs are accepted so far.

  Scenario: A staff caller gets the upload view for a Story's picture
    Given an editor connected to a site with MCP
    And the site would record any upload slot that is asked for
    When the editor runs "files request --purpose 'The cover for the budget Story' --accept image --story story-1 --image-type cover-illustration" on papyrus
    Then the result names the view "upload"
    And the answer names the Story "story-1", the image type "cover-illustration" and the purpose "The cover for the budget Story"
    And no upload slot was taken

  Scenario: A Reference's picture is asked for the same way
    Given an editor connected to a site with MCP
    When the editor runs "files request --purpose 'The figure from the filing' --accept image --reference ref-1 --image-type inline-photo" on papyrus
    Then the answer names the Reference "ref-1", the image type "inline-photo" and the purpose "The figure from the filing"

  Scenario: A host without Apps gets the one line to run on the command line
    Given an editor connected to a site with MCP
    When the editor runs "files request --purpose 'The cover' --accept image --story story-1 --image-type cover-illustration" on papyrus
    Then the text result holds the line "papyrus images candidates create --story story-1 --image-type cover-illustration --file <path to the picture>"
    And no field of the answer depends on a view

  Scenario: A kind of file that is not built is refused in plain words
    Given an editor connected to a site with MCP
    When the editor runs "files request --purpose 'The meeting transcript' --accept text --story story-1 --image-type cover-illustration" on papyrus
    Then the answer refuses with "is not built yet"
    When the editor runs "files request --purpose 'The filing' --accept image,text --story story-1 --image-type cover-illustration" on papyrus
    Then the answer refuses with "is not built yet"

  Scenario: A PDF is asked for as an attachment of a Reference
    Given an editor connected to a site with MCP
    And the site would record any upload slot that is asked for
    When the editor runs "files request --purpose 'The full OpenAI report' --accept pdf --reference ref-1" on papyrus
    Then the text result holds the line "papyrus references attach-pdf ref-1 --file <path to the PDF>"
    And no upload slot was taken

  Scenario: A PDF is never asked for as a Story's picture
    Given an editor connected to a site with MCP
    When the editor runs "files request --purpose 'The filing' --accept pdf --story story-1" on papyrus
    Then the answer refuses with "attached to a Reference"

  Scenario: The request must say what it is for and which Story or Reference
    Given an editor connected to a site with MCP
    When the editor runs "files request --purpose 'The cover' --accept image --image-type cover-illustration" on papyrus
    Then the answer refuses with "--story or --reference"

  Scenario: Another tenant's backend does not offer it
    Given an editor connected to a tenant-scoped site without a single-publication declaration
    When the editor runs "files request --purpose 'The cover' --accept image --story story-1 --image-type cover-illustration" on papyrus
    Then the answer is the error "unavailable"

  Scenario: A caller who is not staff is refused
    Given an editor connected to a site with MCP
    When a reader runs "files request --purpose 'The cover' --accept image --story story-1 --image-type cover-illustration" on papyrus
    Then the reader is refused and nothing is answered
