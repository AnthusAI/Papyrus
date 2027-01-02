Feature: A list of References draws the ones editors rated highly larger, for as long as their display window lasts
  The Stories' rule (story-prominence.feature) applied to References: ranking only sorts; the editors' star ratings set prominence and dwell. An accepted
  five-star Reference inside its display window leads, an accepted four-star one inside its window is a feature, and every other Reference is a brief in the
  side column of a newspaper front (standard-newspaper-fronts.feature), in the order the list ranked it. A pending Reference is never featured, whatever its stars.

  The display window counts from the day the Reference was accepted (acceptedAt): that is when it reached the public lists, and most References have no
  publication date of their own. The windows and slots are the site's listings.prominence, the same setting and block kinds Stories use (five stars 21 days,
  four stars 7 days by default).

  A references include asks for it with prominence="<block kind>"; a site hook that draws its own list asks page.prominent_references, naming each
  Reference by its key, its source address (what a stock tile links to) or its record. Stock tiles are unchanged. A site whose References
  are unrated, a prominence mode of "position" and an include without prominence (or prominence="none") are drawn as before. The front adds layout names
  only (lead, feature, minimum): no window is in the markup, and the Markdown twin lists the same References as before.

  The References r1 to r8 were accepted 0 to 7 days before the projection day; r9 30 days and r10 40 days before it.

  The ratings are the editors' private ones: the public file carries no star count, and the projection puts each accepted Reference's rating back on the
  record it reads, from the private state, before it draws the page.

  Scenario: A five-star Reference inside its window leads and four-star ones are features; the rest are briefs in ranked order
    Given a Reference site rated "r3" 5, "r2" 4, "r6" 4 and "r9" 5
    When the Reference site is projected
    Then the Reference page "front/index.html" is a newspaper front with "r3", "r2" and "r6" in its main column
    And the Reference page "front/index.html" shows "r3" as lead, "r2" as feature and "r6" as feature
    And the side column of the Reference page "front/index.html" lists "r1", "r4", "r5", "r7", "r8", "r9" and "r10" in that order
    And no Reference is shown twice on the Reference page "front/index.html"
    And the Reference page "front/index.html" carries the layout rules once

  Scenario: The public file carries no star and a five-star Reference still leads
    Given a Reference site rated "r3" 5 and "r2" 4
    When the Reference site is projected
    Then the public file of the Reference site carries no star count
    And the Reference page "front/index.html" shows "r3" as lead and "r2" as feature

  Scenario: A rating outside its window is a brief in its ranked place
    Given a Reference site rated "r9" 5 and "r8" 4 with listings.prominence
      """
      {"dwellDays": {"5": 21, "4": 6}}
      """
    When the Reference site is projected
    Then the Reference page "front/index.html" is a grid of briefs
    And no Reference on the Reference page "front/index.html" is drawn larger than a brief

  Scenario: The include's feature attribute overrides the block kind's feature slots
    Given a Reference site rated "r1" 4, "r2" 4 and "r3" 4
    When the Reference site is projected
    Then the Reference page "one-feature/index.html" shows "r1" as feature
    And the Reference page "one-feature/index.html" shows "r2" only as a brief

  Scenario: An include without prominence, with prominence none, or a site in position mode is drawn as before
    Given a Reference site rated "r3" 5 and "r2" 4
    When the Reference site is projected
    Then the Reference page "plain/index.html" draws no newspaper front
    And the Reference page "off/index.html" draws no newspaper front

  Scenario: A site in position mode features nothing
    Given a Reference site rated "r3" 5 and "r2" 4 with listings.prominence
      """
      {"mode": "position"}
      """
    When the Reference site is projected
    Then the Reference page "front/index.html" draws no newspaper front

  Scenario: A site with no rated References is drawn as before
    Given a Reference site with no ratings
    When the Reference site is projected
    Then the Reference page "front/index.html" draws no newspaper front

  Scenario: The front names layouts only and the Markdown twin is unchanged
    Given a Reference site rated "r3" 5 and "r2" 4
    When the Reference site is projected
    Then the Reference page "front/index.html" carries no dwell window and no tier outside the layout names
    And the Markdown twin of the Reference page "front/index.html" lists the same References as the Reference page "plain/index.html"

  Scenario: A hook that draws its own Reference list asks page.prominent_references
    Given a Reference site rated "r3" 5, "r2" 4 and "r9" 5 whose hook asks page.prominent_references
    When the Reference site is projected
    Then the hook list on the Reference page "hooked/index.html" is "r3" lead, "r2" feature, then "r10", "r9" and "r8" minimum
    And the hook list on the Reference page "hooked/index.html" leaves out a key the snapshot does not hold
    And the hook list on the Reference page "hooked/index.html" names "r8", given by its key and by its address, once

  Scenario: The day a window ends the page is drawn again with the Reference as a brief
    Given a Reference site rated "r2" 4
    And the Reference site has been projected
    When the Reference site is projected again seven days later
    Then the Reference page "front/index.html" is a grid of briefs

  Scenario: A rating that changes the tier changes the page's digest
    Given the Reference rule
    Then a page showing "r2" rated 4 and accepted yesterday has the window pool "r2" feature
    And a page showing "r2" rated 3 has an empty window pool
    And a pending Reference rated 5 has an empty window pool
