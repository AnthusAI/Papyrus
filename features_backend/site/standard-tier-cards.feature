Feature: A site gets prominence tier cards from its home.md includes alone
  Ryan, 2026-12-21: what makes Machines on Machines' home and index pages feature five-star stories largest and longest is a standard Papyrus feature, so Threat
  Intelligence and Shipped get the same layout in their own themes with no site hook code. The include picks the tier (a five-star Story in its dwell window leads,
  a four-star one is a feature, every other is minimum: story-prominence-pages.feature); the standard front end draws it. A lead is the largest card with an eager
  picture; a feature is a large card with its picture beside it; a minimum Story is a brief (small picture, headline, date, blurb), like the short items a newspaper
  sets beside its main story. A post is drawn as a cover, a featured card or a line. A card with no picture draws no empty picture box. The styling is in the
  front end's own CSS, driven by the theme's tokens, and a site's card hook still overrides every card. Public pages show no star value and no review label.

  Background:
    Given a dressed prominence site with the pages
      | page   | include                                                                                                 |
      | front  | kind="listing" sections="2" per="5" prominence="group" streamRows="2" card="large" heading="true"       |
      | lead   | kind="listing" types="article" count="1" card="lead" layout="bare"                                     |
      | posts  | kind="listing" types="article" count="6" prominence="listing" card="post"                              |
      | covers | kind="listing" types="article" count="3" card="cover"                                                  |
      | lines  | kind="listing" types="article" count="3" card="line"                                                   |
    And the prominence ratings "e5" 5, "n4" 5 and "e3" 4

  Scenario: A site with no card hook draws a lead, a feature and a minimum card from the include alone
    When the prominence site is projected
    Then the page "front/index.html" draws a lead card with an eager picture, a feature card and minimum briefs
    And the page "front/index.html" carries the layout rules once

  Scenario: A lead include with no prominence draws the lead card
    When the prominence site is projected
    Then the page "lead/index.html" draws one lead card with an eager picture

  Scenario: A post is drawn as the shape its tier asks for
    When the prominence site is projected
    Then the page "posts/index.html" draws a cover for the lead, a featured card for a feature and lines for the rest
    And the page "covers/index.html" draws 3 covers with no blurb
    And the page "lines/index.html" draws 3 lines with a headline and a date and no picture

  Scenario: A Story with no picture draws no empty picture box
    Given a prominence site whose Stories have no pictures, with the same pages
    And the prominence ratings "e5" 5 and "e3" 4
    When the prominence site is projected
    Then the page "front/index.html" draws a lead, a feature and briefs, none with a picture box
    And a feature with no picture is not drawn in two columns by the layout rules

  Scenario: A card hook still overrides the built-in cards
    Given a prominence site whose card hook takes tier
    And the prominence ratings "e5" 5
    When the prominence site is projected
    Then the hook cards on the page "latest/index.html" are drawn in the newspaper front, minimum ones in its side column
    And the page "latest/index.html" has no built-in card

  Scenario: A card name that is not built in is refused when the site has no hook
    Then an include with card="mini" is refused saying "the site has no card hook and the built-in cards are lead, large, small, post, cover, featured, brief, line"

  Scenario: Public pages show no stars and no automatic-acceptance label
    When the prominence site is projected
    Then no public page of the site prints a star value, a rating or "accepted automatically"
