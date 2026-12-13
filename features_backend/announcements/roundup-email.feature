Feature: An issue of a roundup list is mailed as one issue, and can be looked at before it is sent
  The assembler writes an issue as one block for each Story: the Story's title linked to its own page, then its dek and first paragraph. A list whose template is roundup sends those blocks
  as one email: a subject made from the list, the site and the issue's day, an intro, one entry for each Story and the site's footer, postal address and unsubscribe link. A person's
  lead block before the first entry is the intro. The send and the preview read the words the same way, so what the preview shows is what the send makes. An every-item alert is read as
  before. Nothing in a preview is sent. A Story the assembler found with a cover and four or more stars ends its block with the cover (the site's own rendition, an https address on the
  site's domain); the first Story of the issue shows it across the email and any other as a small picture beside its words, and a Story with no picture is its words only.

  Background:
    Given the weekly list "weekly" named "The weekly" with the template "roundup", sent on Mondays at 04:00 in "America/New_York"
    And the issue for the Monday "2026-12-14" has these words
      """
      [Always\-on agents get identities](https://machines.example/article/3f2a/always-on) Identities of their own. The agents sign in as themselves.

      [Tide tables](https://machines.example/article/9b1c/tide-tables) The new tables are out.
      """

  Scenario: The words become a subject, an intro and one entry for each Story
    When the event for the issue is made
    Then the event's subject is "The weekly from Machines on Machines, December 14"
    And the event's intro is "2 stories from the past week."
    And the event has the entries "Always-on agents get identities" and "Tide tables", each linked to its Story's page

  Scenario: A person's lead block is the intro
    Given a person wrote the lead "Welcome back. Two stories this week."
    When the event for the issue is made
    Then the event's intro is "Welcome back. Two stories this week."

  Scenario: The site's mail is the whole issue in its theme with the reader's own links
    When the site's themed renderer renders the event for a reader
    Then the email's subject is "The weekly from Machines on Machines, December 14"
    And the email's HTML links "Always-on agents get identities" to its Story's page and holds "The new tables are out."
    And the email's HTML and text hold the reader's unsubscribe link and the postal address
    And the email's HTML is in the site's accent colour

  Scenario: An every-item alert is read as an alert
    When the event for an every-item alert is made
    Then the event is the alert of the Story with no issue in it

  Scenario: The preview shows the whole message and sends nothing
    When the Delivery is previewed with the site's email look
    Then the preview's subject is "The weekly from Machines on Machines, December 14"
    And the preview holds the HTML and the plain text of the message with placeholder reader links
    And the preview sent nothing

  Scenario: The preview of an issue is refused without the site's email look
    When the Delivery is previewed without the site's email look
    Then the preview is refused, saying to give emailSettings

  Scenario: The command line writes the message to the files it is given
    When the Delivery is previewed with the site's email look and the command line is given --html and --plain-text files
    Then the HTML file holds the message's HTML and the plain-text file its text

  Scenario: The lead Story's picture runs across the email and a later Story's is a small one beside its words
    Given the issue for the Monday "2026-12-14" has these words with pictures
    When the site's themed renderer renders the event for a reader
    Then the email's HTML shows "https://machines.example/assets/responsive/assets/a/cover-1366.png" 536 pixels wide with the alt text "A tide gauge at dusk"
    And the email's HTML shows "https://machines.example/assets/responsive/assets/b/cover-1024.png" 168 pixels wide with the alt text "A tide table"
    And the email's pictures are images in tables with width and height attributes and no CSS background images
    And the Story with no picture is its words only

  Scenario: The plain text is the same with or without pictures
    Given the issue for the Monday "2026-12-14" has these words with pictures
    When the site's themed renderer renders the event for a reader
    Then the email's plain text holds no picture address
