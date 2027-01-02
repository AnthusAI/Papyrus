Feature: A Concept page indexes the Stories and References filed under it
  A Concept page is an index: its description, then the Stories tagged with the Concept, then the References tagged with it, then (secondary) the Concepts it is mentioned
  with and its trend. The page lists the related Stories and References by the same rules the news index uses, so it ranks and sizes them the same way: Stories are
  ranked by the editors' stars inside the rolling bucket, newest first, and drawn as a newspaper front (an in-window five-star Story leads, an in-window four-star Story
  is a feature, every other Story is a brief in the side column). References are ranked and sized by the Reference prominence rule. The related items are found through
  the relation indexes, never by scanning, and every Story link comes from the projector, so it is the Story's current address whether the site addresses its Stories
  by slug or by id. Nothing caps the list: every related Story is a candidate and the browser shows as many whole briefs as fit. A section with nothing draws nothing,
  as everywhere under the quality floor, and a Concept with neither Stories nor References draws no index at all. The stars stay private: the page names layouts only.

  The Stories are twelve, s01 to s12, published on the day of the projection (s01) and on each of the eleven days before it, alternating articles and posts. Their ratings
  are s01 5 stars, s02 4, s03 3, s04 none, s05 2, s06 3, s07 3, s08 5, s09 3, s10 4, s11 3 and s12 3. The one Concept page is "human-oversight".

  Background:
    Given a Concept site of twelve Stories and the Concept page "human-oversight"

  Scenario: The Stories tagged with the Concept are listed and the others are not
    Given the Stories "s01", "s02", "s03" and "s08" are tagged with the Concept
    When the Concept site is projected
    Then the Concept page lists the Stories "s01", "s02", "s03" and "s08" and no other

  Scenario: A Story page shows the Concept chip exactly when the Concept page lists the Story
    Given a Concept site whose Story pages show a chip for each Concept of the Story
    And the Stories "s01" and "s02" are tagged with the Concept
    And the Story "s03" mentions the Concept
    And the Story "s04" is filed under the Concept through the relation "related_to"
    When the Concept site is projected
    Then the Concept page lists the Stories "s01", "s02", "s03" and "s04" and no other
    And each Story page shows the Concept chip exactly when the Concept page lists the Story

  Scenario: The Stories are in the order of the news index
    Given the Stories "s01", "s02", "s03", "s04", "s05", "s06" and "s07" are tagged with the Concept
    When the Concept site is projected
    Then the Concept page lists the Stories in the order the news index ranks them

  Scenario: The five-star Story leads, the four-star Story is a feature and the rest are briefs in the side column
    Given the Stories "s01", "s02", "s03", "s04", "s05" and "s06" are tagged with the Concept
    When the Concept site is projected
    Then the Concept page shows "s01" as lead, "s02" as feature and the other Stories as minimum
    And the Concept page is a newspaper front with "s01" and "s02" in its main column and "s03", "s06", "s04" and "s05" in its side column
    And nothing is set below the main column of the Concept page
    And the Concept page carries the layout rules once

  Scenario: A site with no ratings draws the plain card grid a listing draws
    Given the Concept site has no ratings
    And the Stories "s01", "s02" and "s03" are tagged with the Concept
    When the Concept site is projected
    Then the Stories of the Concept page are the plain card grid
    And the cards are the cards a listing include draws for the same Stories
    And the Concept page carries no layout rules and no script

  Scenario: On a rated site where nothing is inside a display window every Story is a brief
    Given the Stories "s03", "s05", "s06" and "s07" are tagged with the Concept
    When the Concept site is projected
    Then every Story of the Concept page is a minimum card in prominence rows

  Scenario: A draft, an unpublished Story and a Story under the quality floor are not listed
    Given the Concept site has a quality floor of 3 stars
    And the Stories "s01", "s02", "s03", "s04", "s05" and "s06" are tagged with the Concept
    And the Story "s06" is withdrawn
    And a Story "draft" that was never published is tagged with the Concept
    When the Concept site is projected
    Then the Concept page lists the Stories "s01", "s02" and "s03" and no other

  Scenario: There is no cap on the Stories
    Given thirty Stories are tagged with the Concept
    When the Concept site is projected
    Then the Concept page sends all 30 Stories to the page

  Scenario: On a site that addresses its Stories by id every Story link is the current address
    Given the Concept site addresses its Stories by id
    And the Stories "s01", "s02" and "s03" are tagged with the Concept
    And the knowledge snapshot lists a stale address for a Story of the Concept
    When the Concept site is projected
    Then every Story link of the Concept page is the address of the Story by its id and its current slug
    And no stale address from the knowledge snapshot is on the Concept page
    When the Story "s03" is published again under the slug "s03-renamed" and the Concept site is projected
    Then the Concept page links "s03" at its id with the slug "s03-renamed"

  Scenario: A Spanish edition lists only the Spanish translations of the tagged Stories
    Given the Concept site serves a Spanish edition
    And the Stories "s01", "s02" and "s03" are tagged with the Concept
    And "s01" and "s02" are translated into Spanish
    When the Concept site is projected
    Then the Spanish Concept page lists the Spanish translations of "s01" and "s02" at their own Spanish addresses
    And the Spanish Concept page lists no English Story and not "s03"
    And the Spanish Concept page headings are in Spanish

  Scenario: An accepted, rated Reference tagged with the Concept is listed and sized like the Stories
    Given the public snapshot holds the accepted References "a" with 5 stars and "b" with 3 stars
    And the public snapshot also holds the pending Reference "c"
    And the References "a", "b", "c" and "d" are tagged with the Concept
    When the Concept site is projected
    Then the Concept page lists the References "a" and "b" and no other
    And the Reference "a" is the lead and the Reference "b" a brief
    And the Reference cards link out to their sources and show their own summaries
    And no captured text is on the Concept page

  Scenario: A site that does not rate its References draws plain tiles
    Given the public snapshot holds the accepted References "a" and "b" without ratings
    And the References "a" and "b" are tagged with the Concept
    When the Concept site is projected
    Then the Reference cards of the Concept page are the plain tiles of a references include

  Scenario: A Reference tagged through the legacy relation counts and a relation between two References does not
    Given the public snapshot holds the accepted References "a" with 5 stars, "b" with 3 stars and "c" with 3 stars
    And the Reference "a" is tagged with the Concept through the relation "tagged_with"
    And the Reference "b" is tagged with the Concept through the relation "related_to"
    And the Reference "c" is related to the Reference "a" through the relation "related_to"
    When the Concept site is projected
    Then the Concept page lists the References "a" and "b" and no other

  Scenario: The index comes first, then the neighbourhood and the trend
    Given the Stories "s01" and "s02" are tagged with the Concept
    And the public snapshot holds the accepted References "a" with 5 stars and "b" with 3 stars
    And the References "a" and "b" are tagged with the Concept
    When the Concept site is projected
    Then the Concept page has its description, then the Stories, then the References
    And the Markdown twin has the description, the Stories, the References, the neighbourhood and then the trend

  Scenario: A section with nothing draws nothing, and a Concept with neither draws no index
    Given the Stories "s01" and "s02" are tagged with the Concept
    When the Concept site is projected
    Then the Concept page has a Stories heading and no References heading
    Given the public snapshot holds the accepted References "a" with 5 stars
    And the Reference "a" is tagged with the Concept
    And the Stories "s01" and "s02" are no longer tagged with the Concept
    When the Concept site is projected
    Then the Concept page has a References heading and no Stories heading
    Given the Reference "a" is no longer tagged with the Concept
    When the Concept site is projected
    Then the Concept page has no index, no heading, no empty box and no sentence about it

  Scenario: A page that is not a Concept page is unchanged and the block belongs on a wiki page
    Given a maker page "acme" in the wiki section
    And the Stories "s01" and "s02" are tagged with the Concept
    When the Concept site is projected
    Then the page of "acme" has no Concept index
    And an article that includes the Concept index is refused saying it belongs on a wiki page

  Scenario: The stars, the tiers and the dwell windows stay private
    Given the Stories "s01", "s02", "s03" and "s04" are tagged with the Concept
    And the public snapshot holds the accepted References "a" with 5 stars and "b" with 3 stars
    And the References "a" and "b" are tagged with the Concept
    When the Concept site is projected
    Then the Concept page, its Markdown twin and llms-full.txt carry no star value, no dwell window and no tier except the layout names

  Scenario: The Markdown twin and llms-full list what the page lists, as links, in the order the page reads them
    Given the Stories "s01", "s02", "s03" and "s04" are tagged with the Concept
    And the public snapshot holds the accepted References "a" with 5 stars and "b" with 3 stars
    And the References "a" and "b" are tagged with the Concept
    When the Concept site is projected
    Then the Markdown twin lists the Stories of the Concept page as links in the order the page reads them
    And the Markdown twin lists the References of the Concept page as links in the order the page reads them
    And the Markdown twin does not show the include line
    And llms-full.txt lists the same Stories under the same headings

  Scenario: A new tag, a new rating and the end of a display window each draw the Concept page again, and an unrelated Story does not
    Given the Stories "s01" and "s02" are tagged with the Concept
    And the public snapshot holds the accepted References "a" with 5 stars and "b" with 3 stars
    When the Concept site is projected
    Then tagging the Story "s03" changes what the Concept pages are drawn from
    And tagging the Reference "a" changes what the Concept pages are drawn from
    And rating the Story "s02" 3 stars changes what the Concept pages are drawn from
    And the day the five-star display window of "s01" ends changes what the Concept pages are drawn from
    And rating the Story "s09" 4 stars, which is not tagged with the Concept, changes nothing the Concept pages are drawn from

  Scenario: A new rating of a tagged Story draws its Concept page again
    Given the Stories "s03" and "s04" are tagged with the Concept
    When the Concept site is projected
    And an editor rates the Story "s04" 5 stars and the story-stars task runs
    Then the Concept page shows "s04" as lead, "s03" as minimum
    And the Concept page of a Concept the Story is not tagged with was not drawn again

  Scenario: A public language missing a Concept heading is refused naming the key
    Given the Concept site serves a Spanish edition
    And the Spanish strings of the Concept site lack "concept.stories"
    When the Concept site is projected
    Then the Concept projection is refused naming "es-419: concept.stories"
