@backend
Feature: A rating whose page rewrite fails is rewritten on the retry
  Rating a Story asks the site to record the rating and rewrite the listing pages it moves. When that rewrite fails, for example because the data store
  ran out of time reading the published summaries, the rating must not be kept as handled: the retry finds it new and rewrites the pages.
  A whole-table read whose page is too large for the store's time limit reads the same place again in smaller pages.

  Scenario: The retry rewrites the pages after a failed pass
    Given a published Story stored at 4 stars and now rated 5
    When the page rewrite times out
    Then the stored rating is still 4
    And the retry rewrites the listing pages and stores 5

  Scenario: A page too large for the store's time limit is read again in smaller pages
    Given the store times out on pages larger than 250 rows
    When every published summary is listed with pages of 1000
    Then every summary is read, from the same token, in pages of 500 and then 250
