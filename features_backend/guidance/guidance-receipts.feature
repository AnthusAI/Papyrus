Feature: Guidance reads give a receipt and picture writes can quote it
  The hosted server keeps no session, so it cannot remember what an agent read. Each guidance read returns a receipt that says which guidance was
  read and at which version, and a write that puts a picture on a Story can quote it, the way a write quotes the version it read. A receipt is
  plain text, not a secret: it is evidence that travels with the work, and it changes nothing about the write that quotes it.

  Background:
    Given a site whose figure rules are at version 4 and whose design system is at version 3

  Scenario: Reading the figure rules returns a receipt
    When an agent reads "figures rules show" on the command line as JSON
    Then the result's receipt is "figure-rules@4"

  Scenario: A figure check returns a receipt for the rules and the design system it applied
    When an agent reads "figures check" with a figure that passes, on the command line as JSON
    Then the result's receipt is "figure-rules@4+design@3"

  Scenario: The neutral default is named in the receipt
    When an agent reads "figures check --neutral-default" with a figure that passes, on the command line as JSON
    Then the result's receipt is "figure-rules@4+design@neutral"

  Scenario: The design system read on its own
    When an agent reads "figures design show" on the command line as JSON
    Then the result's receipt is "design@3"

  Scenario: Rendering writes the receipt beside the pictures
    Given a Chromium is available to render with
    And a figure folder "plain" holding a clean one-tile figure
    When an agent runs the figures command "papyrus figures render plain --neutral-default --out pictures" in the working folder
    Then "pictures/plain.figure.json" in the working folder holds the receipt "figure-rules@packaged+design@neutral"

  Scenario: The style for a section and an image type
    Given image guidelines at version 1 with the image type "cover-photo" and the section "news"
    When the visual style is resolved for the section "news", the use "cover" and the image type "cover-photo"
    Then the result's receipt is "style@1:news:cover-photo"

  Scenario: A write takes the receipt and is otherwise unchanged
    When an agent puts a picture on the Story with "images apply candidate-1 --story story-1 --use cover --alt 'A cabinet' --version-id v-3 --guidance figure-rules@4+design@3"
    Then the site's apply operation received the same arguments as without the flag
    And the receipt "figure-rules@4+design@3" is kept for the write's checks

  Scenario: A malformed receipt is refused with the usage line
    When an agent puts a picture on the Story with "images apply candidate-1 --story story-1 --use cover --alt 'A cabinet' --version-id v-3 --guidance nonsense"
    Then the picture write is refused with "invalid_argument" and the usage line of "images apply"
    And the site's apply operation was not called

  Scenario: The same on the hosted tools
    When the agent sends "figures rules show" to the papyrus tool for a receipt
    Then the result's receipt is "figure-rules@4"
