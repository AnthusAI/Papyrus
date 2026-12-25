Feature: Bring a picture in with sign-in only
  An editor, or an agent working for one, brings a picture in as a candidate for a Story with only a sign-in: from a file on the command line, or through an upload address
  on the hosted tools. The picture can come with its dark twin and its credit. The address is private storage, never the site's media; the stored bytes decide what the
  picture is, not what the caller said; a file that fails its checks is deleted and no candidate is recorded. The command line and the hosted tools make the same candidate.

  Background:
    Given I am signed in as an editor of the site and hold no AWS credentials
    And a Story "story-1" of this site

  Scenario: Upload from the command line with a dark twin
    Given a picture file "cover.png" and its dark twin "cover.dark.png"
    When the command line runs "papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --dark-file cover.dark.png --ours"
    Then a candidate with origin "upload" exists for story-1 with a dark twin
    And both files are under the private candidate prefix and nothing was written under "media/"
    And the run was the signed-in editor's and not an operator's
    And the candidate records me, "cli", the SHA-256 of each file and that it is ours

  Scenario: The hosted tools issue a slot and record the candidate
    Given a picture file "cover.png" of 2 MB
    When the hosted tools run "images uploads create" for the file "cover.png"
    Then the answer has an upload address that expires within ten minutes
    When the bytes are put to that address and the hosted tools run "images candidates create --upload"
    Then the candidate equals the one the command line makes for the same file, apart from ids, times and "mcp"

  Scenario: The stored bytes decide, not the caller
    Given a JPEG file "photo.jpg"
    When I ask for a slot for "image/png" and put the JPEG there
    Then "images candidates create" is refused with "invalid_argument" naming the type
    And the file is deleted and no candidate exists
    And the slot's catalog row expires at once

  Scenario Outline: A file that cannot be a Story picture is refused
    Given <file>
    When I bring in the file with its dark twin "<dark>"
    Then it is refused naming <reason> and no candidate exists

    Examples:
      | file                         | dark         | reason         |
      | a PDF named cover.png        | none         | the type       |
      | a picture over the limit     | none         | the size limit |
      | a dark twin of another shape | tall.png     | the shape      |

  Scenario: Another site's Story
    Given a Story "story-9" of another site
    When I ask for a slot for the Story "story-9" on the hosted tools
    Then the hosted tools answer "not_found" and issue no address

  Scenario: A reader's token
    When a signed-in reader runs "images uploads create" on the hosted tools
    Then the answer is refused as forbidden and no address is issued

  Scenario: A drawn figure
    Given a picture file "cover.png" and its dark twin "cover.dark.png"
    And a figure record "figure.json"
    When the command line runs "papyrus images candidates create --story story-1 --image-type cover-diagram --file cover.png --dark-file cover.dark.png --figure figure.json"
    Then a candidate with origin "figure" exists and carries the figure's record

  Scenario: A figure is refused for an image type that does not take figures
    Given a picture file "cover.png" and its dark twin "cover.dark.png"
    And a figure record "figure.json"
    When the command line runs "papyrus images candidates create --story story-1 --image-type cover-photo --file cover.png --figure figure.json"
    Then it is refused because the image type takes no "figure" and no candidate exists
    And no upload slot was asked for and no catalog row was written

  Scenario: A third-party picture needs its credit
    Given a picture file "cover.png" and its dark twin "cover.dark.png"
    When the command line runs "papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png"
    Then it is refused saying a credit is needed and nothing was stored

  Scenario: A credited third-party picture keeps its credit, licence and source
    Given a picture file "cover.png" and its dark twin "cover.dark.png"
    When the command line runs "papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --credit 'A. Photographer' --licence 'CC BY 4.0' --source-url https://example.org/photo"
    Then the candidate records the credit "A. Photographer", the licence "CC BY 4.0" and the source "https://example.org/photo" and that it is not ours

  Scenario: The same picture brought in twice is one file and one candidate
    Given a picture file "cover.png" and its dark twin "cover.dark.png"
    When the command line runs "papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --ours"
    And the command line runs "papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --ours"
    Then there is one stored file and one candidate for story-1

  Scenario: Saying whose a picture is replaces what was said the first time it was brought in
    Given a picture file "cover.png" and its dark twin "cover.dark.png"
    When the command line runs "papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --credit 'Photo: Pat'"
    And the command line runs "papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --ours"
    Then there is one stored file and one candidate for story-1
    And that candidate is ours with no credit, and keeps who added it and who said so
    When the command line runs "papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --credit 'Photo: Pat'"
    Then the candidate records the credit "Photo: Pat" and that it is not ours

  Scenario: An agent reads the candidate with its provenance and a preview address
    Given a picture file "cover.png" of 2 MB
    When an agent brings "cover.png" in on the hosted tools and runs "images candidates show" for it
    Then the answer holds the provenance of an agent through "mcp" and a short-lived preview address and not the file path

  Scenario: One size limit for every way in
    Then the picture size limit of the command line, the upload function and the newsroom is one number with its reason beside it

  Scenario: A wrong image type takes no upload slot
    Given a picture file "cover.png" and its dark twin "cover.dark.png"
    When the command line runs "papyrus images candidates create --story story-1 --image-type no-such-type --file cover.png --dark-file cover.dark.png --ours"
    Then it is refused naming the image type "no-such-type" and its choices
    And no upload slot was asked for and no catalog row was written

  Scenario: The hosted tools check the image type before issuing a slot
    Given a picture file "cover.png" of 2 MB
    When the hosted tools ask for a slot for "cover.png" under the image type "no-such-type"
    Then the hosted tools answer "image_type_unknown" and issue no address
    And no upload slot was asked for and no catalog row was written

  Scenario: An upload slot nobody uses expires
    Given a picture file "cover.png" of 2 MB
    When the hosted tools run "images uploads create" for the file "cover.png"
    Then the slot's catalog row expires a day after it was issued and holds no file
    And the site's Item table removes a row by itself once its expiry has passed

  Scenario: A completed upload is kept
    Given a picture file "cover.png" of 2 MB
    When the hosted tools run "images uploads create" for the file "cover.png"
    And the bytes are put to that address and the hosted tools run "images candidates create --upload"
    Then the slot's catalog row no longer expires
    When the hosted tools run "images uploads create" for the file "cover.png"
    Then the slot's catalog row no longer expires

  Scenario: A slot that expired is refused in plain words
    Given a picture file "cover.png" of 2 MB
    When the hosted tools run "images uploads create" for the file "cover.png"
    And the slot expires and the table removes its catalog row
    And the bytes are put to that address and the hosted tools try "images candidates create --upload"
    Then the hosted tools answer "invalid_argument" saying the upload slot has expired
    And no candidate exists and no catalog row was written again
