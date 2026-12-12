Feature: A Story's cover lives in its front matter and the page draws it once
  `papyrus images apply --use cover` records the cover in the front matter (`image`, `imageDark`, `imageAlt` and the `coverImage` record with its credit) and puts
  no line for it in the text. The standard front end draws that cover first in the article from the front matter, so the cover is kept in one place and is never
  in the page twice. A cover that an editor or the newsroom's picker already drew in the text (the same stored picture) is left as written, and an `image` that
  is only a card picture (no `coverImage` record for it) draws nothing new.

  Scenario: A cover recorded in the front matter is drawn first in the article
    Given a Story whose front matter records the cover "assets/story/cover.png" with its dark twin and the credit "Photo: A. Person"
    And the Story's text has no image line
    When the page's source is made
    Then the page draws the cover "assets/story/cover.png" once, first, with its dark twin and the credit "Photo: A. Person"

  Scenario: A cover already drawn in the text is not drawn again
    Given a Story whose front matter records the cover "assets/story/cover.png" with its dark twin and the credit "Photo: A. Person"
    And the Story's text already draws "assets/story/cover.png"
    When the page's source is made
    Then the page draws the cover "assets/story/cover.png" once, where the text had it

  Scenario: A card picture that is not a recorded cover adds nothing to the article
    Given a Story whose front matter has only the card picture "assets/story/card.png"
    And the Story's text has no image line
    When the page's source is made
    Then the page source is the text as written
