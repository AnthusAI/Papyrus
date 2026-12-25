Feature: An editor or an agent attaches a PDF to a Reference through the connector or the command line
  A Reference whose captured text is cut off or thin gets its full text from the source's PDF. The connector cannot read files on a person's machine, so it takes an upload slot,
  the caller puts the bytes to the slot's private address, and references attach-pdf completes the upload and has the server read the text with the editor's own extractor. On the
  command line, --file does all of it in one command. The size limit, the PDF check, the editors-only permission and the tenant check are the newsroom Upload PDF button's.

  Scenario: The full text of an attached PDF becomes the Reference's capture
    Given a Reference whose captured text is thin
    When the editor asks for an upload slot for a PDF and attaches it with its upload id
    Then the server read the text of the stored PDF as the Reference's capture
    And the Reference's stored capture is full

  Scenario: The command line's --file does the whole thing in one command
    Given a Reference whose captured text is thin
    When the editor attaches a PDF file from this machine
    Then the PDF was put to the slot's address exactly once
    And the Reference's stored capture is full

  Scenario: A PDF over the size limit is refused with the limit named
    Given a Reference whose captured text is thin
    When the editor asks for an upload slot for a PDF of 8000001 bytes
    Then the request is refused naming "8 MB"

  Scenario: A file that is not a PDF is refused before anything is uploaded
    Given a Reference whose captured text is thin
    When the editor attaches a file from this machine that is not a PDF
    Then the request is refused naming "not a PDF"
    And no upload slot was requested

  Scenario: A dry run changes nothing
    Given a Reference whose captured text is thin
    When the editor attaches a PDF file from this machine as a dry run
    Then no upload slot was requested
    And the Reference's stored capture is thin

  Scenario: A PDF the server cannot read is deleted
    Given a Reference whose captured text is thin
    And the server finds no text in the PDF
    When the editor asks for an upload slot for a PDF and attaches it with its upload id
    Then the request is refused naming "looks like a scan"
    And the stored PDF was deleted

  Scenario: Another publication's Reference is refused
    Given a Reference that belongs to another publication
    When the editor asks for an upload slot for a PDF
    Then the request is refused as forbidden
