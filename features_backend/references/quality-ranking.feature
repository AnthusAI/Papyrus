@backend @quality-ranking
Feature: The time-decayed quality ranking is one specified module
  Every list of Stories and References that ranks by quality does it with one module, src/papyrus_content/quality_ranking.py, written down in
  docs/quality-ranking.md. Each item scores its quality (the human rating before the Cyclotron's guess) times 0.5 to the power of its age in whole UTC days over a
  seven-day half-life, and the highest score comes first (Ryan, 2026-12-11: a four-star item from today ranks above a five-star item from three days ago, and a
  five-star item keeps its lead over a newer four-star one for two days). Only the gap between two items' dates decides their order, so building the page a
  week later does not reorder them. Nothing is ever dropped: an item with no date scores 0 and follows every dated one. The Stories listings, the References includes, the Worth Watching row and the home page all call it.

  Before the age, the order is three, four and five stars (the most stars first), then items nobody rated by Cyclotron confidence with the unscored last,
  then one and two stars. Equal items go to the newest arrival and then the key. A missing confidence is not a number: it ranks below every scored item.

  With the site's quality floor on (three-star-floor.feature) the unrated and one-to-two-star tiers cannot reach a public page, so the public order is the
  rating and then the confidence among items at the floor. The newsroom keeps every tier, and a site with no floor keeps every tier everywhere.

  Scenario: The newest window comes first
    Given Stories published in three different weeks
    When they are ranked with week windows
    Then every Story of the newest week precedes every Story of the next

  Scenario: A human rating beats a prediction
    Given a four-star Reference with low Cyclotron confidence and an unrated one with high confidence in the same window
    When they are ranked
    Then the four-star Reference comes first

  Scenario: Unscored is not fifty percent
    Given an accepted Reference the Cyclotron never scored, and scored unrated ones with confidence 0.5 and 0.0
    When they are ranked
    Then the unscored Reference comes after both scored ones

  Scenario: Low ratings sink
    Given a one-star Reference the Cyclotron likes and an unrated one it does not
    When they are ranked
    Then the unrated Reference comes first

  Scenario: Today's four stars beat five stars from three days ago
    Given a five-star Reference from three days ago, a five-star one from two days ago and a four-star one from today
    When they are ranked
    Then the order is the two-day-old five-star, the four-star, then the three-day-old five-star

  Scenario: Only the gap between two items decides, not the day the page is built
    Given a five-star Reference from three days ago, a five-star one from two days ago and a four-star one from today
    When the ranking is made today and a week later
    Then both orders are the same

  Scenario: An updated Story counts as new
    Given a four-star Story first published three weeks ago and updated today, and a four-star Story published two days ago
    When the Stories are listed newest first and ranked with day windows
    Then the updated Story comes first both times

  Scenario: A subset keeps the order
    Given a ranked list of Stories
    When a section filter is applied to it
    Then the filtered list is in the same relative order as the whole list ranked

  Scenario: Nothing is dropped
    Given a ranked list of Stories and References, rated and unrated and some with no date
    Then every item is still in the ranked list

  Scenario: One implementation
    Then the Stories, the References, the Worth Watching row and the home page order with the functions of quality_ranking and define no ranking of their own
