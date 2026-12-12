Feature: Saving a story version with the pictures its text uses, signed in
  An agent or editor writes a story as a text file next to the picture files it uses. "papyrus stories save-revision-from-files
  --images <folder>" saves the next version with every picture the text points at, exactly as the newsroom editor's "Insert image"
  would: one media row per picture on the new version, and one stored file per picture under assets/<story slug>/. The text
  is saved with each picture's address rewritten to the stored one. Both ::image{src="..."} lines and Markdown
  ![...](...) pictures count when the address is a relative path found inside the folder; web addresses and pictures
  the folder does not hold are left alone. A picture named like another with ".dark" before the extension
  (figure.png and figure.dark.png), or one named by srcDark, is the dark-mode version: it is stored too and the
  ::image line gets an explicit srcDark. Every file is checked before anything is uploaded: at most 10 MB, a PNG, JPEG,
  GIF, WebP, AVIF or SVG picture, and a dark version with the same proportions as its light version (within 0.5%).
  A rejection names the file and nothing is uploaded or saved. "--dry-run" prints what would be stored (file, media id, stored
  path, size and dark pairing) and asks for nothing. Running the same command again does not upload, store or add rows twice:
  a picture already stored for the story keeps its exact path, even if the story's address has since changed, and a name
  holding different content is numbered (-2), never overwritten. The pictures named by the front matter (image, cover,
  ogImage, thumbnail and their Night counterparts) follow the body: a bare file name from the folder is stored and replaced by
  its stored path, and a stored path that the body's pictures have since been numbered away from (chart.png became chart-2.png)
  is moved to the new path, so the card and the social image name the file that was just stored, never an older one. Web
  addresses and renditions are left alone. Pictures never move when the story is published or given a real address; a story
  with only a generated draft address uses it, as the editor does.
  The command needs only the person's sign-in. Each new picture goes to the site through an upload slot; the site's image
  function checks it from the stored bytes, stores it, and saves the version with its rows in one transaction, so a save
  stores all of its pictures or none. The hosted tools do not offer the command, because it reads a folder.

  Background:
    Given I am signed in to the site as an editor, with no AWS credentials
    And a story "hello" with a first draft
    And a folder of pictures

  Scenario: A picture and its dark version are uploaded and the text points at the stored paths
    Given the folder holds "chart.png" at 800 by 400 pixels and "chart.dark.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When the story is saved with the folder of pictures
    Then the save succeeds
    And the saved text points at "assets/hello/chart.png" with srcDark "assets/hello/chart.dark.png"
    And the new version has media rows for "assets/hello/chart.png" and "assets/hello/chart.dark.png"
    And the media row for "assets/hello/chart.png" is a body image stored at "media/assets/hello/chart.png" named "chart.png"
    And the stored files are "media/assets/hello/chart.png" and "media/assets/hello/chart.dark.png"
    And the new version can be published

  Scenario: A Markdown picture is uploaded too, and a web picture is left alone
    Given the folder holds "photo.png" at 300 by 200 pixels
    And the new text has a Markdown picture "photo.png" and a Markdown picture "https://example.com/web.png"
    When the story is saved with the folder of pictures
    Then the saved text has the Markdown picture "assets/hello/photo.png" and the Markdown picture "https://example.com/web.png"
    And the new version has media rows for "assets/hello/photo.png"

  Scenario: The plan lists each picture, its dark version and where it is stored
    Given the folder holds "chart.png" at 800 by 400 pixels and "chart.dark.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When the save of the folder of pictures is planned
    Then the plan lists "chart.png" with its media id, "media/assets/hello/chart.png" and its size in bytes
    And the plan lists "chart.dark.png" as the dark version of "chart.png"

  Scenario: A picture over 10 MB is rejected by name
    Given the folder holds "huge.png" larger than 10 MB
    And the new text is an image line for "huge.png"
    When the story is saved with the folder of pictures
    Then the save is rejected naming "huge.png" and "10 MB"
    And nothing was written to the backend or to storage

  Scenario: A file that is not a supported picture type is rejected by name
    Given the folder holds a file "notes.txt" with some text
    And the new text is an image line for "notes.txt"
    When the story is saved with the folder of pictures
    Then the save is rejected naming "notes.txt" and "PNG, JPEG, GIF, WebP, AVIF or SVG"
    And nothing was written to the backend or to storage

  Scenario: A dark version with different proportions is rejected by name
    Given the folder holds "chart.png" at 800 by 400 pixels and "chart.dark.png" at 800 by 500 pixels
    And the new text is an image line for "chart.png"
    When the story is saved with the folder of pictures
    Then the save is rejected naming "chart.dark.png" and "aspect ratio"
    And nothing was written to the backend or to storage

  Scenario: A dark version off by a pixel of rounding is accepted
    Given the folder holds "chart.png" at 1000 by 500 pixels and "chart.dark.png" at 1000 by 501 pixels
    And the new text is an image line for "chart.png"
    When the story is saved with the folder of pictures
    Then the save succeeds

  Scenario: An explicit srcDark file with any name is uploaded as the dark version
    Given the folder holds "chart.png" at 800 by 400 pixels and "night.png" at 800 by 400 pixels
    And the new text is an image line with src "chart.png" and srcDark "night.png"
    When the story is saved with the folder of pictures
    Then the saved text points at "assets/hello/chart.png" with srcDark "assets/hello/night.png"

  Scenario: Running the same save again does not duplicate media rows or stored files
    Given the folder holds "chart.png" at 800 by 400 pixels and "chart.dark.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When the story is saved with the folder of pictures
    And the story is saved again with the same text and the same folder
    Then the second save succeeds
    And the second save found the stored files already in place
    And each version has exactly one media row for each of "assets/hello/chart.png" and "assets/hello/chart.dark.png"
    And the media ids are the same ones the editor and the Markus import derive from the version and the stored path
    And the stored files are still just "media/assets/hello/chart.png" and "media/assets/hello/chart.dark.png"

  Scenario: A story with only a generated draft address stores its pictures under that address, as the editor does
    Given the story's address becomes "draft-unsectioned-1a2b3c4d"
    And the folder holds "chart.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When the story is saved with the folder of pictures
    Then the saved text points at "assets/draft-unsectioned-1a2b3c4d/chart.png" with no srcDark
    And the stored files are "media/assets/draft-unsectioned-1a2b3c4d/chart.png" and "media/assets/draft-unsectioned-1a2b3c4d/chart.png"

  Scenario: Giving the story a real address later does not move its pictures, and a re-run keeps the stored path
    Given the story's address becomes "draft-unsectioned-1a2b3c4d"
    And the folder holds "chart.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When the story is saved with the folder of pictures
    And the story's address becomes "a-real-title"
    And the story is saved again with the same text and the same folder
    Then the second save succeeds
    And the saved text points at "assets/draft-unsectioned-1a2b3c4d/chart.png" with no srcDark
    And the second save found the stored files already in place
    And the stored files are "media/assets/draft-unsectioned-1a2b3c4d/chart.png" and "media/assets/draft-unsectioned-1a2b3c4d/chart.png"

  Scenario: A different picture under a name already used is numbered, never overwritten
    Given the folder holds "chart.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When the story is saved with the folder of pictures
    And the picture "chart.png" is replaced by a different one at 600 by 300 pixels
    And the story is saved again with the same text and the same folder
    Then the saved text points at "assets/hello/chart-2.png" with no srcDark
    And the stored files are "media/assets/hello/chart.png" and "media/assets/hello/chart-2.png"

  Scenario: A card picture named by a bare file name in the front matter is uploaded and points at the stored path
    Given the folder holds "chart.png" at 800 by 400 pixels and "cover.png" at 800 by 450 pixels
    And the new text is an image line for "chart.png"
    And the front matter names the card picture "cover.png"
    When the story is saved with the folder of pictures
    Then the saved front matter has the card picture "assets/hello/cover.png"
    And the new version has media rows for "assets/hello/chart.png" and "assets/hello/cover.png"
    And the stored files are "media/assets/hello/chart.png" and "media/assets/hello/cover.png"

  Scenario: A card picture holding the old stored path follows a picture that was numbered
    Given the folder holds "chart.png" at 800 by 400 pixels and "chart.dark.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    And the front matter names the card pair "assets/hello/chart.png" and "assets/hello/chart.dark.png"
    When the story is saved with the folder of pictures
    And the picture "chart.png" is replaced by a different one at 600 by 300 pixels
    And the picture "chart.dark.png" is replaced by a different one at 600 by 300 pixels
    And the story is saved again with the same text and the same folder
    Then the saved text points at "assets/hello/chart-2.png" with srcDark "assets/hello/chart.dark-2.png"
    And the saved front matter has the card pair "assets/hello/chart-2.png" and "assets/hello/chart.dark-2.png"

  Scenario: A card picture that is a web address or a rendition is left alone
    Given the folder holds "chart.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    And the front matter names the card picture "/assets/responsive/assets/hello/chart-1024.png"
    When the story is saved with the folder of pictures
    Then the save succeeds
    And the saved front matter has the card picture "/assets/responsive/assets/hello/chart-1024.png"

  Scenario: A card picture with a leading slash keeps it
    Given the folder holds "chart.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    And the front matter names the card picture "/assets/hello/chart.png"
    When the story is saved with the folder of pictures
    And the picture "chart.png" is replaced by a different one at 600 by 300 pixels
    And the story is saved again with the same text and the same folder
    Then the saved front matter has the card picture "/assets/hello/chart-2.png"

  Scenario: The folder command works with sign-in only
    Given the folder holds cover.png, cover.dark.png, chart.png and chart.figure.json
    And the draft's front matter says "image: cover.png" and "imageDark: cover.dark.png" and its body has an image line for "chart.png"
    When the story is saved with the folder of pictures
    Then the command is not refused as an operator command
    And one new version exists whose text names the stored paths
    And it has a MediaAsset row for "cover.png", "cover.dark.png" and "chart.png"
    And the version's actor is me, via cli

  Scenario: A figure with no dark picture where the site requires one
    Given the folder holds cover.png, cover.dark.png, chart.png and chart.figure.json
    And the draft's front matter says "image: cover.png" and "imageDark: cover.dark.png" and its body has an image line for "chart.png"
    And this site requires a dark picture for every figure
    When the story is saved with the folder of pictures
    Then the save is refused naming "chart.png" and nothing was uploaded or saved

  Scenario: One bad file stops everything
    Given the folder holds cover.png, cover.dark.png, chart.png and chart.figure.json
    And the draft's front matter says "image: cover.png" and "imageDark: cover.dark.png" and its body has an image line for "chart.png"
    And "chart.png" is larger than the limit
    When the story is saved with the folder of pictures
    Then the save is refused naming "chart.png" and no version exists

  Scenario: A stale version id
    Given the folder holds "chart.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When I save with a version id that is no longer current
    Then it is refused as stale and no version or MediaAsset row exists

  Scenario: Running it again
    Given the folder holds "chart.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When I run the same command twice
    Then the second version names the same stored paths and no file was uploaded again

  Scenario: Dry run
    Given the folder holds "chart.png" at 800 by 400 pixels
    And the new text is an image line for "chart.png"
    When I save with --dry-run
    Then one line per picture is printed and no slot was asked for

  Scenario: The help no longer asks for AWS
    When I run "papyrus stories save-revision-from-files --help"
    Then the text does not contain "AWS" or "--auth iam"
