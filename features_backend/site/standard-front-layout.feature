Feature: A site gets the Machines on Machines index page layout from its page files and theme
  Ryan, 2026-12-21: "use the index page layouts from Machines on Machines on both Threat Intelligence and Shipped", and what lived only in that site's own code becomes a
  standard Papyrus feature. standard-tier-cards.feature draws the cards; this is the page around them. A page file asks for the head of the page with
  ::include{kind="top"}: the best Story as a large lead with its picture, a side column of the site's own blocks and a panel of the latest posts. It asks for its
  sections with layout="front": a large heading linked to the section's page, the newspaper front, and the link to the rest. The lead shows whatever its age, and a part
  with nothing to show is not drawn, so a quiet week still has a composed page. A site supplies its own drawing for a Story with no cover, its own label over the lead and
  its theme's colours, type and spaces; it copies no layout code. A page that asks for none of this is what it was, byte for byte.

  Background:
    Given a front layout site whose Stories have pictures, with the pages
      | page    | include                                                                                                                                             |
      | front   | kind="top" type="article" heading="Top stories" more="/essays/" moreLabel="All essays" side="about" posts="article" postsCount="4" postsMore="/notes/" |
      | alone   | kind="top" type="article"                                                                                                                             |
      | none    | kind="top" type="post" side="about" posts="post"                                                                                                     |
      | empty   | kind="top" type="post" side="nothing" posts="post"                                                                                                   |
      | groups  | kind="listing" sections="2" per="5" prominence="group" layout="front" heading="true" more="More {section}"                                           |
      | beats   | kind="listing" sections="3" per="5" by="field:beat" prominence="group" layout="front" heading="true"                                                  |
      | one     | kind="top" type="article" section="river" by="field:beat"                                                                                            |

  Scenario: The head of a page is a lead with its picture, a side column and the latest posts
    Given the front layout ratings "e5" 5
    When the front layout site is projected
    Then the top of "front/index.html" has the parts "head, lead, side, posts" in that order
    And the lead of "front/index.html" is "e5" with an eager picture, the label "Essays", a date and a blurb
    And the posts panel of "front/index.html" lists 4 Stories, newest first, and not "e5"
    And the page "front/index.html" carries the front layout rules once, after the prominence rules

  Scenario: The lead shows when every Story is old
    Given the front layout ratings "e5" 5
    And it is 200 days later
    When the front layout site is projected
    Then the lead of "front/index.html" has a picture
    And the sections of "groups/index.html" are grids of briefs with pictures

  Scenario: A part with nothing to show is not drawn
    When the front layout site is projected
    Then the top of "alone/index.html" has the parts "lead" in that order
    And the top of "alone/index.html" has the shape "lead"
    And the top of "none/index.html" has the parts "side" in that order
    And "empty/index.html" has no top at all

  Scenario: Sections are ordered by their best recent Story, named, linked and followed by the way to the rest
    Given the front layout ratings "n2" 5 and "e3" 4
    When the front layout site is projected
    Then the sections of "groups/index.html" are "Notes, Essays"
    And each section of "groups/index.html" links its name and "More" to its own page
    And the page "groups/index.html" draws "n2" as a lead and "e3" as a feature

  Scenario: A site that has rated nothing still draws the layout
    When the front layout site is projected
    Then the sections of "groups/index.html" are grids of briefs with pictures

  Scenario: A site's section can be a front matter field
    When the front layout site is projected
    Then the sections of "beats/index.html" are "river, harbour"
    And the lead of "one/index.html" is "e2" with an eager picture, the label "Essays", a date and a blurb

  Scenario: A site supplies its own drawing and label, and a stored cover wins over the drawing
    Given a front layout site with card_picture and card_kicker hooks whose Story "e2" alone has a stored cover
    And the front layout ratings "e1" 5
    When the front layout site is projected
    Then the lead of "front/index.html" shows the site's drawing of "e1", hidden from assistive technology, under the site's label
    And "e2" shows its stored cover and no drawing

  Scenario: A card hook can leave an entry to the standard card
    Given a front layout site whose card hook draws only "e1" and returns nothing for the rest
    When the front layout site is projected
    Then on "groups/index.html" "e1" is the site's own card and every other Story is a standard card

  Scenario: The Markdown twin of a top lists its Stories and says what its side column says
    Given the front layout ratings "e5" 5
    When the front layout site is projected
    Then the twin of the top at "front/index.md" lists 5 Stories with "e5" first and the side column's words after it

  Scenario Outline: A mistake in a page file is refused
    Then a front layout include with <attributes> is refused saying "<message>"

    Examples:
      | attributes                                                  | message                          |
      | kind="top"                                                  | needs type                       |
      | kind="top" type="article" postsMore="/x/"                   | go with posts                    |
      | kind="top" type="article" color="red"                       | unknown attributes: color        |
      | kind="listing" types="article" layout="front"               | needs prominence                 |
      | kind="listing" sections="2" by="beat"                       | by names a front matter field    |
      | kind="listing" types="article" by="field:beat"              | goes with sections               |

  Scenario: A page that does not ask for the layout is unchanged
    When the front layout site is projected
    Then the pages "latest/index.html" and "all/index.html" carry no front layout rules or markup
