Feature: Index pages draw the Stories that earned prominence larger, for as long as their display window lasts
  Ryan's rule (2026-12-09): ranking only sorts; the editors' star ratings set prominence and dwell (story-prominence.feature has the pure rule). This feature is
  the rule on the pages a site serves. A listing include that asks for prominence, a section's front page, the home of
  sections, the first page of a section listing, a collection or a tag, and a hook that calls page.prominent all make the same plan: a five-star Story inside its
  dwell window is the lead, a four-star Story inside its window is a feature, every other Story is a minimum card in the existing ranking order, and nothing is
  shown twice. The pages draw the plan as a newspaper front (standard-newspaper-fronts.feature): the lead and the features in a main column, the minimum
  Stories as briefs in a side column beside it. The cards are in reading order and the layout rules ride with the page that draws them (a page that draws no
  front carries none). A hook that calls page.prominent still gets the plan's rows.

  A site with no ratings, a prominence mode of "position" or an include of prominence "none" is drawn exactly as it was. On a site whose Stories are rated, a block
  that asks for prominence is always drawn in the prominence rows, so a block with no Story inside its window shows every Story as a minimum card: a three-star
  Story is never drawn larger than the stars allow (Ryan, 2026-12-10). The stars stay private: the pages name layouts only (lead, feature, minimum), and no data file, Markdown twin, llms.txt, feed or sitemap carries a tier, a
  star value or a dwell window.

  The Stories are seven essays (e1 published on the day of the projection, e7 six days earlier) and five notes (n1 today, n5 four days earlier).

  Background:
    Given a prominence site of seven essays and five notes, the newest published on the day of the projection

  Scenario: A site with no ratings is drawn exactly as before
    When the prominence site is projected
    And the prominence site is projected on the same day again
    Then every page is byte for byte what it was
    And no page of the site carries prominence rows, a tier or the layout rules
    And the site publishes no prominence stylesheet

  Scenario: Each home group features its own section's five-star Story
    Given the prominence ratings "e5" 5 and "n4" 5
    When the prominence site is projected
    Then the "essays" group of the page "groups/index.html" shows "e5" as lead
    And the "notes" group of the page "groups/index.html" shows "n4" as lead
    And the "essays" group of the page "groups/index.html" shows only Stories of its own section
    And no Story is shown twice on the page "groups/index.html"
    And the page "groups/index.html" carries the layout rules once

  Scenario: An include that does not ask for prominence, or asks for none, stays the plain ranked list
    Given the prominence ratings "e5" 5 and "n4" 5
    When the prominence site is projected
    Then the page "plain/index.html" shows no prominence rows
    And the page "off/index.html" shows no prominence rows
    And the page "latest/index.html" shows "n4" as lead

  Scenario: A listing include features the whole selection's Stories, once, inside the count it was asked for
    Given the prominence ratings "e5" 5, "n4" 5 and "e3" 4
    When the prominence site is projected
    Then the page "latest/index.html" shows "n4" as lead
    And the page "latest/index.html" shows "e5" as feature
    And the page "latest/index.html" shows "e3" as feature
    And no Story is shown twice on the page "latest/index.html"
    And the page "latest/index.html" is a newspaper front with "n4", "e5" and "e3" in its main column and "n1" and "e1" first in its side column

  Scenario: A Story past its dwell window is a minimum card, in its ranked place
    Given a prominence site whose listings.prominence is
      """
      {"dwellDays": {"5": 3, "4": 1}}
      """
    And the prominence ratings "e5" 5 and "e1" 4
    When the prominence site is projected
    Then the page "latest/index.html" shows "e1" as feature
    And the page "latest/index.html" shows "e5" only as a minimum card

  Scenario: On a rated site, a block with no Story inside its window shows every Story as a minimum card
    Given a prominence site whose listings.prominence is
      """
      {"dwellDays": {"5": 3, "4": 1}}
      """
    And the prominence ratings "e7" 5 and "n5" 4
    When the prominence site is projected
    Then every Story on the page "groups/index.html" is a minimum card in prominence rows
    And every Story on the page "latest/index.html" is a minimum card in prominence rows
    And every Story on the page "latest/index.html" is a brief in a grid of briefs
    And the page "plain/index.html" shows no prominence rows

  Scenario: A card hook that takes tier is told lead, feature or minimum
    Given a prominence site whose card hook takes tier
    And the prominence ratings "e5" 5 and "e3" 4
    When the prominence site is projected
    Then the hook card of "e5" on the page "latest/index.html" was given tier lead
    And the hook card of "e3" on the page "latest/index.html" was given tier feature
    And the hook card of "e1" on the page "latest/index.html" was given tier minimum

  Scenario: A card hook without tier is called as it always was and its cards sit in the rows
    Given a prominence site whose card hook does not take tier
    And the prominence ratings "e5" 5
    When the prominence site is projected
    Then the hook cards on the page "latest/index.html" are drawn in the newspaper front without a tier
    And the page "plain/index.html" shows no prominence rows

  Scenario: A prominence mode of position features nothing
    Given a prominence site whose listings.prominence is
      """
      {"mode": "position"}
      """
    And the prominence ratings "e5" 5, "n4" 5 and "e3" 4
    When the prominence site is projected
    Then no page of the site carries prominence rows, a tier or the layout rules

  Scenario: A section front draws its lead and its feature in the main column and the briefs beside them
    Given the prominence ratings "e5" 5 and "e3" 4
    When the prominence site is projected
    Then the page "essays/index.html" is a newspaper front with "e5" and "e3" in its main column and "e1" and "e2" first in its side column
    And nothing is set below the main column of the page "essays/index.html"
    And the page "essays/index.html" shows "e3" as feature
    And the page "essays/index.html" carries the layout rules once

  Scenario: A section's listing pages show each Story once, and page two is a plain grid
    Given the prominence ratings "e5" 5 and "e3" 4
    When the prominence site is projected
    Then every Story of the "essays" section is on exactly one of its listing pages
    And the page "essays/page/2/index.html" is a plain grid
    And no Story is shown twice on the page "essays/index.html"

  Scenario: The home of sections features each section's own Stories
    Given the prominence ratings "e5" 5 and "n4" 5
    When the prominence site is projected
    Then the page "index.html" shows "e5" as lead
    And the page "index.html" shows "n4" as lead
    And no Story is shown twice on the page "index.html"

  Scenario: A collection is planned on its first page only
    Given the prominence ratings "n4" 5, "e5" 4 and "e3" 4
    When the prominence site is projected
    Then the page "everything/index.html" shows "n4" as lead
    And the page "everything/index.html" shows "e5" as feature
    And no Story is shown twice on the page "everything/index.html"
    And the page "everything/page/2/index.html" is a plain grid

  Scenario: A tag page is planned on its first page
    Given the prominence ratings "e5" 5
    When the prominence site is projected
    Then the page "tags/river/index.html" shows "e5" as lead

  Scenario: A site without section fronts has its flat home and section listings planned
    Given a prominence site of the same Stories with no section fronts
    And the prominence ratings "e5" 5 and "n4" 4
    When the prominence site is projected
    Then the page "index.html" shows "e5" as lead
    And the page "index.html" shows "n4" as feature
    And the page "essays/index.html" shows "e5" as lead
    And no Story is shown twice on the page "index.html"

  Scenario: A hook that builds its own page gets the plan the include makes for the same selection
    Given a prominence site whose hook page asks page.prominent for its listing
    And the prominence ratings "e5" 5, "n4" 5, "e3" 4 and "e2" 4
    When the prominence site is projected
    Then the hook page places the Stories exactly as the include of the same selection does
    And the hook page places "n4" as lead in a lead row
    And the hook page places "e5" as feature in a feature row

  Scenario: A hook page with nothing featured gets every Story as a minimum card in the ranked order
    Given a prominence site whose hook page asks page.prominent for its listing
    When the prominence site is projected
    Then the hook page places every Story as a minimum card in the order the ranking gave

  Scenario: A block kind that does not exist is refused naming the kinds
    Given a prominence site whose hook page asks page.prominent for a block that does not exist
    Then the site refuses the page.prominent block saying "page.prominent block must be one of home, group, sectionFront, listing"

  Scenario: An include that asks for prominence it cannot draw is refused
    Then an include with prominence="huge" is refused saying "prominence must be one of home, group, sectionFront, listing, none"
    And an include with prominence="listing" layout="bare" is refused saying "takes the default grid"
    And an include with lead="2" is refused saying "go with prominence"
    And an include with prominence="listing" streamRows="x" is refused saying "streamRows must be a whole number"
    And a listings.prominence of {"slots": {"menu": {}}} is refused saying "listings.prominence.slots"

  Scenario: A four-star Story whose window ends overnight is corrected by the stale pass, and a second pass rewrites nothing
    Given the prominence ratings "e7" 4
    And the prominence site is projected
    And the page "all/index.html" shows "e7" as feature
    When two days pass with no write
    And the stale-listings pass runs
    Then the page "all/index.html" shows "e7" only as a minimum card
    And the page "index.html" shows no prominence rows
    And a second stale-listings pass rewrites nothing

  Scenario: A rating that moves a Story into a feature slot without moving the order rewrites listing pages and no Story page
    Given the prominence ratings "e1" 3
    And the prominence site is projected
    And the order of the home page is remembered
    When a prominence editor rates "e1" 4 stars and the story-stars task runs
    Then the task records the rating and rewrote listing pages and no Story page
    And the task rewrote the pages "index.html", "essays/index.html" and "everything/index.html"
    And the task did not rewrite the pages "plain/index.html" and "off/index.html"
    And the listing order of the home page is the same as before
    And the page "essays/index.html" shows "e1" as feature

  Scenario: The same rating twice rewrites nothing
    Given the prominence site is projected
    When a prominence editor rates "e1" 4 stars and the story-stars task runs
    And the story-stars task runs again for the prominence Story "e1"
    Then the second run reports that nothing was recorded and no page was rewritten

  Scenario: No public file carries a tier, a star value or a dwell window
    Given the prominence ratings "e5" 5, "n4" 5, "e3" 4 and "e6" 1
    When the prominence site is projected
    Then the page "index.html" shows "e5" as lead
    And no data file, Markdown twin, llms.txt, feed or sitemap carries a tier, a star value or a dwell window
    And the pages name layouts only: every tier is lead, feature or minimum and no page prints a rating
