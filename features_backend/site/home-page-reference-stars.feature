Feature: A list of accepted References never prints a star rating
  Ryan, 2026-12-10: "Now we have a page layout that naturally features higher-quality references more prominently and so there is no need to show the star
  rating." This reverses the 2026-11-04 rule that tiles and rows showed an editor's stars. The stars still order a list and size a newspaper front
  (reference-prominence.feature), but no card prints them: no star icons, no "4 of 5 stars", no data-stars attribute. The stylesheet has no star rules.

  Background:
    Given a home-page site whose pages place confident, recommended, recent, weekly, daily and weekly confident grids

  Scenario: A rated accepted tile shows no stars
    Given editors rated these References: "Accepted one" 4, "Accepted eight" 2
    When the home-page-snapshot task runs
    Then the "confident" grid on "by-confidence/index.html" shows "Accepted one" with no stars
    And the "confident" grid on "by-confidence/index.html" shows "Accepted eight" with no stars

  Scenario: A rated pending Reference shows no stars and keeps the Cyclotron's confidence
    Given editors rated these References: "Pending mid" 5
    When the home-page-snapshot task runs
    Then the "recommended" grid on "suggested/index.html" shows "Pending mid" with no stars
    And the "recommended" grid on "suggested/index.html" shows "Pending mid" with its confidence

  Scenario: A rating changed after the page was built still prints nothing
    Given editors rated these References: "Accepted one" 4
    And the home-page-snapshot task has run
    When an editor rates "Accepted one" 1 stars and the home-page-snapshot task runs again
    Then the "confident" grid on "by-confidence/index.html" shows "Accepted one" with no stars

  Scenario: The stylesheet draws no stars
    When the home-page-snapshot task runs
    Then the home-page stylesheet has no star rules
