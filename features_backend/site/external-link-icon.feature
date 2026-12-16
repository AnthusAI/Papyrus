Feature: Every link that leaves the site ends with the same external-link icon
  Ryan, 2026-12-15: "Anytime we link to a third-party site, we need to show the ... icon." The standard front end draws it the same way everywhere a reader
  is sent to somebody else's page: the source in an article's References list, the ordinary links in an article's text, and the headline of a Reference
  card (Findings pages, Related findings, See also lists, a Concept page's findings). A site has no setting for it and no copy of it.

  The rules are the same everywhere. The icon is drawn only for an absolute address on another host: a card or a link that opens one of the site's own pages,
  and a link to the site's own address, carry none. The icon is decoration, hidden from screen readers; where the link really opens a new tab, a visually hidden
  "(opens in a new tab)" inside the link says so, in the page's language. A link that holds only a picture, a page action and a link that opts out are left alone.
  The look (size, spacing, the hidden note) is Papyrus's stylesheet css/papyrus-links.css, linked on every page before the site's own stylesheets.

  Scenario: A link in an article's text that leaves the site ends with the icon
    Given a Papyrus site at "https://news.example"
    When the site renders an article with the text "See [their report](https://other.example/report) for the figures."
    Then the link "their report" ends with the external-link icon
    And the icon is hidden from screen readers

  Scenario: The icon stays with the end of the link's text and never wraps onto a line of its own
    Given a Papyrus site at "https://news.example"
    When the site renders an article with the text "See [their report on the long road](https://other.example/report)."
    Then the last character of the link "their report on the long road" and its icon are one unbreakable group
    And the stylesheet keeps that group on one line

  Scenario: A link to one of the site's own pages carries no icon
    Given a Papyrus site at "https://news.example"
    When the site renders an article with the text "See [our guide](/guide/) and [the home page](https://news.example/) and [www](https://www.news.example/x)."
    Then the link "our guide" has no icon
    And the link "the home page" has no icon
    And the link "www" has no icon

  Scenario: A link that holds only a picture carries no icon
    Given a Papyrus site at "https://news.example"
    When the site renders an article with the text "[![A chart](https://other.example/chart.png)](https://other.example/chart)"
    Then the page has no external-link icon

  Scenario: A Reference card whose headline goes to the source ends the headline with the icon
    Given a Reference card for "Judges that grade themselves" going to "https://arxiv.org/abs/2610.00001"
    Then the card headline "Judges that grade themselves" ends with the external-link icon

  Scenario: A Reference card that opens the site's own page carries no icon on its headline
    Given a Reference card with its own page at "/findings/judges/" titled "Judges that grade themselves" going to "https://arxiv.org/abs/2610.00001"
    Then the card headline "Judges that grade themselves" has no icon
    And the card's "Read the original" link ends with the icon and says it opens in a new tab

  Scenario: A Reference card that points at the site's own address carries no icon
    Given a Papyrus site at "https://news.example"
    And a Reference card on that site titled "Our own post" going to "https://news.example/posts/ours/"
    Then the card headline "Our own post" has no icon

  Scenario: The spoken note is in the page's language
    Given a Papyrus site whose address is "https://news.example" and whose language is "es-419"
    When the site renders an article with the text "Mira [la fuente](https://otro.example/f)[@fuente].\n\n::citations"
    Then the page's References heading is "Referencias"
    And the page's bibliography link says "(se abre en una pestaña nueva)"

  Scenario: Every page links the stylesheet that draws the icon and the citation numbers
    Given a Papyrus site at "https://news.example"
    Then the standard front end publishes "css/papyrus-links.css" and links it before the site's stylesheets
