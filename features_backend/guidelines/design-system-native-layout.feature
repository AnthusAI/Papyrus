@cli
Feature: A design system kept the way a Claude design system is kept is published with its guide, and its colors keep figures calm and off the page
  A design system can be written as a folder in the native layout: `design-system.json` names it, `tokens.json` holds the tokens, `figures.json` maps the
  figure roles to those tokens, `README.md` is the brand book, each `components/NAME/README.md` is a component's guidelines, and the fonts and worked examples
  sit beside them. That is how a Claude design system artifact keeps its files, so a design system made there can be dropped into a site's repository and
  published as it is. Papyrus keeps every text file of such a folder, and the brand book and guidelines become the design system's guide: an agent reads
  them with `papyrus figures show-design-system --guide` before drawing.

  The roles themselves are checked in both themes when any design system is loaded. A figure is an object on a page, so its ground must differ from the
  page colour (the `page` role). A figure never inverts a region: text is darker than the fill under it by day and lighter by night, so the focal mark is a
  tinted highlight, not a dark tile. And no role is pure white or pure black. Everything is checked against an in-memory backend that fails on any table
  scan; no site and no AWS account is reached.

  Background:
    Given a site that stores no design system yet

  Scenario: A native folder is published with every text file, its fonts and its title
    Given a design system folder "native" in the native layout titled "Machines on Machines Figures", with a brand book and one component's guidelines
    When the folder "native" is pushed with the reason "Native layout"
    Then the push saved version 1
    And the stored design system holds design-system.json, figures.json, tokens.json, README.md, the component's README.md and preview, and the worked example
    And the stored design system holds the two fonts and leaves out the hidden file
    And the stored design system is named "Machines on Machines Figures"

  Scenario: The guide is listed by default and printed in full with --guide
    Given a design system folder "native" in the native layout titled "Machines on Machines Figures", with a brand book and one component's guidelines
    And the folder "native" has been pushed with the reason "Native layout"
    When an agent shows the site's design system
    Then the printed text contains "README.md, components/Node/README.md"
    And the printed text contains "papyrus figures show-design-system --guide"
    When an agent shows the site's design system with its guide
    Then the printed text contains "===== README.md ====="
    And the printed text contains "Neutral first; colour only where the idea is."
    And the printed text contains "===== components/Node/README.md ====="

  Scenario: A native folder downloads back as the same folder and draws the same
    Given a design system folder "native" in the native layout titled "Machines on Machines Figures", with a brand book and one component's guidelines
    And the folder "native" has been pushed with the reason "Native layout"
    When an agent pulls the design system into the new folder "pulled"
    Then the folder "pulled" holds the files of "native" except the hidden file, with the same bytes
    And loading the folder "pulled" gives a native design system with the same guide as "native"

  Scenario: A figures.json that names its own tokens is refused
    Given a design system folder "native" in the native layout titled "Native", with a brand book and one component's guidelines
    And the figures.json of "native" names the tokens file "other.json"
    When the folder "native" is pushed with the reason "Native layout"
    Then the push was refused saying "figures.json takes its tokens from tokens.json"
    And no row and no file is stored

  Scenario: A ground the same colour as the page is refused, in either theme
    Given a design system folder "flat" whose dark ground is the dark page colour
    When the folder "flat" is pushed with the reason "Flat"
    Then the push was refused saying "dark: the figure's ground (#0d0f12) is 1.00:1 against the page (#0d0f12); it needs 1.08:1 so the figure stands out from the page"
    And no row and no file is stored

  Scenario: An inverted focal tile is refused
    Given a design system folder "inverted" whose focal mark is a dark tile with light text
    When the folder "inverted" is pushed with the reason "Inverted"
    Then the push was refused saying "light: on-focal (#f7f7f7) is lighter than focal (#111111); a figure never inverts a region"
    And no row and no file is stored

  Scenario: Pure white is refused
    Given a design system folder "stark" whose inset is pure white by day
    When the folder "stark" is pushed with the reason "Stark"
    Then the push was refused saying "light: figure role inset is pure white (#ffffff); figures never use pure white or pure black"
    And no row and no file is stored
