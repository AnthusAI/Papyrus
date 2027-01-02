Feature: The person's review and the star rating happen together at the publish request
  Ryan (2026-12-12): agents do every checklist step before the publish request, and the person's review of readers and the star rating are one touchpoint.
  The agreed rules do not change: an agent only suggests stars, a person confirms them, and only a named person closes the review of readers. A site opts in
  with the design-system setting publishReviewAndRatingTogether. Its publish request then shows the suggested stars and says that approving also confirms
  them and records the approver's review. When that person's approval publishes, the suggested stars become their rating and the review step is closed in
  their name. A site without the setting works as before.

  Scenario: The publish request shows the suggested stars and what approving records
    Given a site that works this way and a Story with 4 suggested stars and its review of readers open
    Then the publish request says "Suggested stars: 4" and that approving confirms the stars and records the review

  Scenario: A request for a Story with no suggestion says to rate it
    Given a site that works this way and a Story with no suggested stars and its review of readers open
    Then the publish request says "No stars are suggested yet"

  Scenario: A person's approval confirms the stars and closes the review in their name
    Given a site that works this way and a Story with 4 suggested stars and its review of readers open
    When "Dana Editor" approves publishing
    Then the Story is rated 4 stars
    And the review of readers is done and was closed by the person "Dana Editor"

  Scenario: A review already closed is left as it is
    Given a site that works this way and a Story with 3 suggested stars and its review of readers done
    When "Dana Editor" approves publishing
    Then the Story is rated 3 stars
    And the review of readers was not closed again

  Scenario: A site without the setting is not changed
    Given a site that does not work this way and a Story with 4 suggested stars and its review of readers open
    Then the publish request adds nothing
    When "Dana Editor" approves publishing
    Then nothing is rated and the review of readers is still open
