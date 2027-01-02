Feature: A block of Stories that features one is drawn as a newspaper front
  Ryan, 2026-12-10, reviewed on a local preview and approved: an index block reads like a newspaper front page. The editors' stars choose the sizes
  (story-prominence-pages.feature); the standard front end arranges them. The lead and the features go in a main column two thirds wide, and the minimum Stories
  are briefs (a small picture, the headline, the date and the blurb) in a side column beside it. Briefs never go below the main column: a row of small items
  under the large ones reads as part of them. Copy lengths vary, so the server does not decide how many briefs fit. It sends the block kind's candidates, best
  first (listings.prominence.slots.<kind>.briefs, or an include's briefs); the side column is exactly as tall as the main column and shows as many whole briefs
  as fit, hiding the rest whole, never cut. Room left under the last brief is filled with words: a small script shows a shown brief's blurb (three lines at
  most) whole where every shown brief still fits. A block with no lead and no feature is a grid of briefs. Blurbs are the same colour at every size, and no
  text is set below 14px. A site with no ratings is drawn exactly as it was.

  Background:
    Given a prominence site of seven essays and five notes, the newest published on the day of the projection

  Scenario: The lead and the features go in the main column and every minimum Story in the side column, in the ranked order
    Given the prominence ratings "n4" 5, "e5" 4 and "e3" 4
    When the prominence site is projected
    Then the page "latest/index.html" is a newspaper front with "n4", "e3" and "e5" in its main column and "n1" and "e1" first in its side column
    And the side column of the page "latest/index.html" holds every minimum Story of the block in the ranked order
    And nothing is set below the main column of the page "latest/index.html"
    And the page "latest/index.html" carries the layout rules once

  Scenario: A minimum Story is a brief with its picture, headline, date and blurb
    Given a prominence site whose Stories have pictures and blurbs
    And the prominence ratings "e5" 5
    When the prominence site is projected
    Then a minimum card on the page "latest/index.html" is a brief with its picture, headline, date and blurb

  Scenario: On a rated site, a block with nothing featured is a grid of briefs
    Given a prominence site whose listings.prominence is
      """
      {"dwellDays": {"5": 3, "4": 1}}
      """
    And the prominence ratings "e7" 5
    When the prominence site is projected
    Then every Story on the page "latest/index.html" is a brief in a grid of briefs

  Scenario: A card hook that takes tier draws its own minimum card in the side column
    Given a prominence site whose card hook takes tier
    And the prominence ratings "e5" 5
    When the prominence site is projected
    Then the hook cards on the page "latest/index.html" are drawn in the newspaper front, minimum ones in its side column

  Scenario: A block kind sends the number of briefs its setting names
    Given a prominence site whose listings.prominence is
      """
      {"slots": {"listing": {"briefs": 2}, "sectionFront": {"briefs": 2}}}
      """
    And the prominence ratings "e5" 5
    When the prominence site is projected
    Then the side column of the page "all/index.html" holds 2 briefs
    And the side column of the page "essays/index.html" holds 2 briefs
    And every Story of the "essays" section is on exactly one of its listing pages

  Scenario: A paged listing sends 8 briefs by default, so the briefs that do not fit page 1 are few
    Given a prominence site of seven essays and five notes, the newest published on the day of the projection
    And the prominence ratings "e5" 5
    When the prominence site is projected
    Then the side column of the page "all/index.html" holds 8 briefs

  Scenario: An include's briefs overrides the setting, and an include that caps by rows keeps its rows
    Given a prominence site with the pages
      | page    | include                                                                     |
      | few     | kind="listing" types="article" count="12" prominence="listing" briefs="3"   |
      | rowscap | kind="listing" types="article" count="12" prominence="listing" streamRows="1" |
    And the prominence ratings "e5" 5
    When the prominence site is projected
    Then the side column of the page "few/index.html" holds 3 briefs
    And the side column of the page "rowscap/index.html" holds 5 briefs

  Scenario: The side column fits whole briefs to the main column's height
    Then from a tablet up the side column of a front is as tall as the main column and adds no height of its own
    And the side column wraps the briefs that do not fit into a column that is clipped, so none is cut
    And a brief's blurb shows three lines at most unless the page marks it whole
    And the front's script marks a shown brief's blurb whole only while every shown brief still fits
    And a feature in the main column sits on a panel

  Scenario: Blurbs are body text in one colour and no text on a front is set below 14px
    Then a brief's blurb sets no colour of its own
    And every font size in the front's layout rules is at least 14px
    And a blurb is set at the size and line height of an article's own text in every tier, and a brief's headline is no smaller

  Scenario: A site with no ratings carries no front, no layout rules and no script
    When the prominence site is projected
    Then no page of the site carries prominence rows, a tier or the layout rules
    And no page of the site carries the front's script
