Feature: Published Stories rank by the editors' private stars, decayed by age
  An editor can rate a Story from one to five stars (setItemStars). Those stars are private editorial judgement, and now they also shape what a reader
  sees first: Ryan's words are "we're going to rank posts by quality also just like every story, so the posts page should be just like the others:
  most-recent time-bucketed posts from the last week, ranked by star rating."

  The rule is the one References follow (home-page-human-ratings.feature, quality-ranking.feature), applied to Stories wherever the site lists them: listing
  includes (::include{kind="listing"}), the featured slot of a listing page, the home page's list, a section's listing page (/articles/), a collection page
  (/posts/) and a tag page. Ryan, 2026-12-11: a four-star Story from today ranks above a five-star one from three days ago. Each Story scores its stars (five,
  four and three count 5, 4 and 3; unrated 0.9; two and one stars 0.5 and 0.25) times 0.5 to the power of its age in whole UTC days over a half-life of seven
  days (``week``, the default) or one day (``day``); the highest score comes first and equal scores keep their newest-first order. The age is counted from the
  Story's last real update (its date, an ``updated`` the author wrote, or from its second version on the day that version was published). "none" is the plain
  newest-first list.

  Only the gap between two Stories' dates decides their order, so time alone never reorders a listing (the prominence dwell windows still change with time,
  story-prominence-pages.feature). Nothing disappears: a Story with no date follows every dated one. A Story is rated on its working Item version and the
  rating is read at projection time from a private store in the projection lock table (never beside the pages); the feeds, the sitemap and llms.txt keep
  date order, and no star value, score or hint is written to any public file. A site where nothing is rated lists exactly as it did before, byte for byte.

  When an editor changes a rating, the site records it and re-renders only the listing pages whose order the rating changed: no Story page, no page whose
  order did not move, and no scan of the Items beyond the one that changed.

  Background:
    Given a site of seven Stories this week, one five-star candidate on Monday of that week, and two Stories from the week before

  Scenario: Nothing is rated, so every listing is exactly what it was
    When the site is projected again
    Then every page is byte for byte what it was
    And the "latest" listing is eight, seven, six, five, four, three, star, old-a, old-b

  Scenario: A five-star Story stays the hero above six newer, lower-rated Stories of its week
    Given the editors rated "star" 5 stars and "eight", "seven", "six", "five", "four" and "three" 2 stars
    When the site is projected again
    Then the "hero" listing is star
    And the lead slot of the "posts" listing page is star

  Scenario: Stars rank first, decayed by age, with unrated Stories above the low ratings
    Given the editors rated "seven" 5, "six" 4, "five" 3, "four" 2 and "three" 1 stars
    When the site is projected again
    Then the "latest" listing is seven, six, five, eight, star, old-a, four, old-b, three

  Scenario: A five-star Story from last week still leads newer unrated ones, and nothing is dropped
    Given the editors rated "old-b" 5 stars and "eight" 1 star
    When the site is projected again
    Then the "latest" listing is old-b, seven, six, five, four, three, star, old-a, eight
    And every Story is still on the "posts" listing page

  Scenario: Section pages, collection pages and the home page rank the same way
    Given the editors rated "three" 5 stars
    When the site is projected again
    Then the first Story of the "posts" listing page is three
    And the first Story of the "everything" listing page is three
    And the first Story on the home page is three
    And the feed lists "eight" before "three"

  Scenario: Two days later the order is the same, because only the gap between two Stories' dates decides
    Given the editors rated "star" 5 stars and "three" 1 star
    When the site is projected two days later
    Then the "latest" listing is star, eight, seven, six, five, four, old-a, old-b, three

  Scenario: Time alone never reorders a listing
    Given the editors rated "star" 5 stars
    And the site is projected again
    When two days pass with no write
    Then the "latest" listing still starts with star
    When the stale-listings pass runs
    Then the "latest" listing starts with star
    And a second stale-listings pass rewrites nothing

  Scenario: A day bucket and no bucket
    Given the editors rated "three" 5 stars
    When the site is projected again
    Then the "days" listing is eight, seven, six, three, five, four, star, old-a, old-b
    And the "plain" listing is eight, seven, six, five, four, three, star, old-a, old-b
    And the "latest" listing starts with three

  Scenario: A site can make none its default bucket
    Given a site whose listings.bucket is none and the editors rated "three" 5 stars
    When the site is projected again
    Then the "latest" listing is eight, seven, six, five, four, three, star, old-a, old-b

  Scenario: A bucket that is not day, week or none is a build error naming the setting or the page
    Then a listings.bucket of "month" is refused saying "listings.bucket must be one of day, week, none"
    And an include with bucket "month" is refused saying "bucket must be one of day, week, none"

  Scenario: No star value, score or hint is in any public file
    Given the editors rated "three" 5 stars and "six" 1 star
    When the site is projected again
    Then no file the site holds mentions a star rating, who gave one, or the private rating store

  Scenario: A prominence tier, a star value or a dwell window is in no public data file, Markdown twin, llms.txt, feed or sitemap
    A five-star Story inside its dwell window is drawn as the lead of the pages it is on, and the pages say so with a layout name (data-tier). That layout name
    stops at the HTML: the files agents and feed readers fetch list the same Stories and name no tier, no rating and no window (story-prominence-pages.feature).
    Given the editors rated "three" 5 stars, "six" 4 stars and "five" 1 star
    When the site is projected again
    Then the "posts" listing page draws "three" as the lead and "six" as a feature
    And no public data file, Markdown twin, llms.txt, feed or sitemap mentions a tier, a star value or a dwell window
    And the Markdown twin and llms.txt of the site list "three" and "six" as every other Story

  Scenario: A rating that moves a Story re-renders only the listings that show the move
    Given the site has been projected
    When an editor rates "three" 5 stars and the story-stars task runs
    Then the task records the rating and rewrites the pages "index.html", "latest/index.html", "hero/index.html", "posts/index.html", "everything/index.html" and "days/index.html"
    And the pages "plain/index.html" and "plain/index.md" were not rewritten
    And no Story page was rendered again

  Scenario: The same rating twice, or a rating that moves nothing, rewrites nothing
    Given the site has been projected
    When an editor rates "three" 5 stars and the story-stars task runs
    And the story-stars task runs again for "three"
    Then the second run reports that nothing was recorded and no page was rewritten

  Scenario: Clearing a rating puts the Story back in date order
    Given the editors rated "three" 5 stars
    And the site is projected again
    When an editor clears the rating of "three" and the story-stars task runs
    Then the "latest" listing is eight, seven, six, five, four, three, star, old-a, old-b

  Scenario: A Story nobody has published yet is recorded and renders nothing
    When an editor rates an unpublished Story 4 stars and the story-stars task runs
    Then the task records the rating and rewrites no page

  Scenario: A Story rated before the site had ever heard of a rating is ranked from its first projection
    The private rating store starts empty. A Story it has not seen is read once from its Item rows and remembered, so a rating given before the Story was
    published, or before this feature existed, counts without anyone rating it again.
    Given the editors rated "three" 5 stars
    When the site is projected again
    Then the "latest" listing starts with three
    And the store holds the rating once and a second projection reads it without reading the Items again

  Scenario: Updating a Story corrects a rating the site never heard about
    The site keeps its own copy of the ratings, and the task that refreshes it after a rating can be lost. An update that republishes the Story reads its
    rating again, so an updated Story takes the place its present stars earn.
    Given the editors rated "three" 4 stars and "four" 4 stars
    And the site is projected again
    And an editor rates "three" 5 stars and the story-stars task is lost
    When the Story "three" is updated and published
    Then the "latest" listing starts with three
    And the store holds 5 stars for "three"

  Scenario: A large site's first render remembers its ratings in several small writes
    Given a rating store that refuses an update over DynamoDB's size limit
    When a thousand Stories nobody has seen before are remembered at once
    Then every rating is remembered and no single write went over the limit

  Scenario: A rating store that cannot write does not stop a site from rendering
    Given a rating store that refuses every write
    When a Story rated four stars is looked up for the first time
    Then the listing still has its four stars, and the next render reads it again

  Scenario: A hook that draws its own listing asks the page for the ranking
    A site's hooks module builds some pages itself (Machines on Machines draws /articles/ and /posts/ in its own sections). Those hooks call
    page.ranked(entries) and get the same order the home page and the generated listings use, instead of the plain newest-first page.entries.
    Given a site whose hook page lists the Stories through page.ranked
    Then the hook page lists the Stories newest first
    Given the editors rated "three" 5 stars
    When the site is projected again
    Then the hook page starts with three, eight

  Scenario: A rating that moves the order re-renders the hook page that ranks
    Given a site whose hook page lists the Stories through page.ranked
    And the site has been projected
    When an editor rates "three" 5 stars and the story-stars task runs
    Then the page "hooked/index.html" was rewritten
    And the hook page starts with three, eight
