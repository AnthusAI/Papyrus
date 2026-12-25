Feature: Human ratings shape what the public home page features, and the public file never carries them
  An editor's star rating is a stronger signal than the Cyclotron's confidence, so on the automated home pages it overrides it where it exists. One order
  is shared by every selection that ranks References: three, four and five stars first (the most stars first), then the References nobody rated by the
  Cyclotron's confidence, then one and two stars, so a low rating is a real downgrade and sinks a Reference even when the Cyclotron is sure of it. Equal
  References go to the newest arrival, then to the key. The Cyclotron's confidence stays public as it was. The star count is never public: the snapshot is readable by anyone, so the count (1 to 5) lives
  in the private state the task keeps in the projection lock table, and the projection puts it back on the records in memory, by key, when it builds the pages.
  Who rated it and when are never published either. Each record carries a rank, its position in the shared order, which is how the build orders the page
  without reading anyone's rating. A rating that reorders the page changes the ranks in the file; a rating that moves no rank changes no byte of it, and
  the pages that size or order by the rating are drawn again all the same, through the same debounce as any other change. The "recent" selection with no bucket keeps its newest-accepted order.
  The references include can also sort by age: bucket="week" or bucket="day" scores each Reference's stars (or, unrated, its confidence) times 0.5 to the power of its
  age in whole UTC days over a seven-day or one-day half-life, the highest first (Ryan, 2026-12-11: a four-star Reference from today ranks above a five-star one
  from three days ago; quality-ranking.feature). Only the gap between two dates decides their order, so time alone reorders nothing. What follows describes the
  rolling windows this replaced, kept for history.
  A bucket is a ROLLING window counted back from the UTC day of the render, the same as for Stories (Ryan, 2026-11-05): "week" is the last seven days, the seven
  before that, and so on, and "day" is the last day, the day before, and so on. It is not a calendar day or a Monday week. The date is the one the selection
  already orders by: the accepted time, and for a Reference that has none (a recommended one) its arrival. A rating never moves a Reference to another
  bucket. With time alone a Reference moves to the next older window on the day it turns seven days old (one day for "day"): it then follows every Reference of the
  newer window and is ranked inside the older one. Nothing is dropped. The order depends on the day and never on the time, so a page or a chunk of a paged
  list is written again only when the order it shows changed; a day that moves no Reference across a window rewrites nothing, and nothing is scheduled to
  walk the lists, so a quiet page catches up the next time something re-renders it. A bucket other than day or week is a build error naming the page.
  The ledger rules are unchanged.

  Background:
    Given a home-page site whose pages place confident, recommended, recent, weekly, daily and weekly confident grids

  Scenario: Rated References come first, unrated ones follow by confidence, and low ratings come last
    Given editors rated these References: "Accepted one" 5, "Accepted three" 4, "Accepted eight" 2, "Accepted five" 1
    When the home-page-snapshot task runs
    Then the "confident" grid on "by-confidence/index.html" lists "Accepted one", "Accepted three, contact", "Accepted two", "Accepted four", "Accepted seven", "Accepted six", "Accepted eight", "Accepted five"

  Scenario: A rating beats a prediction in both directions
    Given editors rated these References: "Accepted three" 3, "Accepted eight" 2
    When the home-page-snapshot task runs
    Then the "confident" grid on "by-confidence/index.html" lists "Accepted three, contact", "Accepted two", "Accepted one", "Accepted four", "Accepted seven", "Accepted five", "Accepted six", "Accepted eight"

  Scenario: A Reference a person chose ranks as three stars until someone rates it, when the Cyclotron never predicted it
    A person choosing a Reference (an editor accepting it, or the publication's own X account saving it) is the signal a prediction would only guess at,
    so such a Reference is not asked for a prediction and is not ranked below every machine-found one for want of one (Ryan, 2026-12-10). Until someone rates
    it, it ranks with the default rating, three stars (Ryan, 2026-11-13); its record still shows no stars.
    Given editors rated these References: "Accepted one" 5
    And a person chose "Accepted six", nobody rated it and the Cyclotron never predicted it
    When the home-page-snapshot task runs
    Then the "confident" grid on "by-confidence/index.html" lists "Accepted one", "Accepted six", "Accepted eight", "Accepted two", "Accepted four", "Accepted seven", "Accepted five", "Accepted three, contact"
    And the private state holds no stars for the record titled "Accepted six"

  Scenario: Equal ratings go to the newest arrival
    Given editors rated these References: "Accepted two" 3, "Accepted four" 3, "Accepted seven" 3
    When the home-page-snapshot task runs
    Then the "confident" grid on "by-confidence/index.html" lists "Accepted seven", "Accepted four", "Accepted two", "Accepted eight", "Accepted one", "Accepted five", "Accepted three, contact", "Accepted six"

  Scenario: The recommended selection uses the same order, so a rating can lift or sink a pending Reference
    Given editors rated these References: "Pending mid" 5, "Pending high" 1
    When the home-page-snapshot task runs
    Then the "recommended" grid on "suggested/index.html" lists "Pending mid", "Pending unrecorded confidence", "Pending high"

  Scenario: Recent with no bucket keeps its newest-accepted order whatever the ratings
    Given editors rated these References: "Accepted one" 5, "Accepted eight" 1
    When the home-page-snapshot task runs
    Then the "recent" grid on "newest/index.html" lists "Accepted eight", "Accepted seven", "Accepted six", "Accepted five", "Accepted four", "Accepted three, contact", "Accepted two", "Accepted one"

  Scenario: A week bucket ranks by stars or confidence decayed with a seven-day half-life
    Given editors rated these References: "Accepted one" 5, "Accepted eight" 1
    When the home-page-snapshot task runs
    Then the "recent" grid on "weekly/index.html" lists "Accepted one", "Accepted seven", "Accepted six", "Accepted three, contact", "Accepted five", "Accepted four", "Accepted two", "Accepted eight"

  Scenario: Two days later the order is the same, because only the gap between two dates decides, and none is dropped
    Given editors rated these References: "Accepted one" 5, "Accepted eight" 1
    And the day of the render is 2026-11-02
    When the home-page-snapshot task runs
    Then the "recent" grid on "weekly/index.html" lists "Accepted one", "Accepted seven", "Accepted six", "Accepted three, contact", "Accepted five", "Accepted four", "Accepted two", "Accepted eight"

  Scenario: A day bucket decays with a one-day half-life, so age outweighs stars within days
    Given editors rated these References: "Accepted one" 5, "Accepted eight" 1
    When the home-page-snapshot task runs
    Then the "recent" grid on "daily/index.html" lists "Accepted seven", "Accepted eight", "Accepted six", "Accepted five", "Accepted four", "Accepted one", "Accepted three, contact", "Accepted two"

  Scenario: A bucket works with the confident selection too
    Given editors rated these References: "Accepted one" 5, "Accepted eight" 1
    When the home-page-snapshot task runs
    Then the "confident" grid on "confident-weekly/index.html" lists "Accepted one", "Accepted seven", "Accepted six", "Accepted three, contact", "Accepted five", "Accepted four", "Accepted two", "Accepted eight"

  Scenario: The public file carries no star, the private state keeps the count, and nobody's name or time is published
    Given editors rated these References: "Accepted one" 5, "Accepted three" 4, "Pending mid" 2
    When the home-page-snapshot task runs
    Then no record in the file has a star count, and the file does not list stars among its fields
    And the private state holds 5 stars for the record titled "Accepted one"
    And the private state holds 4 stars for the record titled "Accepted three, contact"
    And the private state holds no stars for the record titled "Accepted two"
    And the private state holds no stars for the record titled "Pending mid"
    And no record in the file names who rated or when
    And no file the site holds mentions who rated or when
    And every record has a rank that is a position in the shared order, from 1 to the number of records

  Scenario: A rating that reorders the page changes the ranks, not the records, and re-renders the pages that read the file
    Given the home-page-snapshot task has run
    When an editor rates "Accepted one" 5 stars and the home-page-snapshot task runs again
    Then the file is written
    And the only differences in the file are the ranks of the References that moved
    And the private state holds 5 stars for "Accepted one" where it held none before
    And the page "by-confidence/index.html" was re-rendered
    And the page "weekly/index.html" was re-rendered
    And no file the site holds mentions who rated or when

  Scenario: A rating that moves no rank changes no byte of the file, and the pages that show the Reference are still drawn again
    Given the home-page-snapshot task has run
    When an editor rates "Accepted eight" 4 stars and the home-page-snapshot task runs again
    Then the file was not written again
    And the file keeps "Accepted eight" at rank 1
    And the private state holds 4 stars for "Accepted eight" where it held none before
    And the pages that read the file were drawn again

  Scenario: Clearing a rating removes it from the private state
    Given editors rated these References: "Accepted one" 5
    And the home-page-snapshot task has run
    When an editor clears the rating of "Accepted one" and the home-page-snapshot task runs again
    Then the private state holds no stars for the record titled "Accepted one"

  Scenario: A site that sizes by stars and cannot find the private ratings is told so and writes no page
    There is no stand-in: drawing every Reference as unrated would write wrong pages. The message names the command that rebuilds the state.
    Given the task has written the site's public file
    And the site cannot find the private ratings
    When the pages are projected again
    Then the projection stops, saying the private ratings "are not there to read" and naming "write-home-page-snapshot"

  Scenario: Ratings that do not hold the References of the file are refused, not read as unrated
    Given the task has written the site's public file
    And the private ratings hold only the first Reference of the file
    When the pages are projected again
    Then the projection stops, saying the private ratings "do not match" and naming "write-home-page-snapshot"

  Scenario: A bucket that is not day or week is a build error naming the page
    Given a home-page site with a page whose references include has the bucket "month"
    Then the build failed saying "pages/bad.md" and "bucket" and "month"
