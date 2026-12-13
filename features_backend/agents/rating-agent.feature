Feature: The rating agent looks at unrated published Stories each day and, at observe, only says what it would rate
  The rating agent is the first always-on agent. Once a day its schedule puts a wake on the site's queue and the procedure runner
  takes it. The agent reads the published Stories that nobody has rated, by the site's head stage index, newest first, and for each asks the site's quality
  decision for the Story's type one question: three stars (the default), four (clearly better than the usual Story), or five (a candidate for a person). A five is never a
  rating: the run lists it as a candidate and nothing more. A person's rating is never touched, and a Story a person rated is never listed.

  What the agent may do is the site's agent policy, not its code. The run asks the one gate whether it may suggest stars (the operation
  "ratings_suggest", which the operation table lets an agent call from the rung propose). At the rung observe the gate says the agent would do it (the dry run, which
  every agent has), so the run records what it would suggest and why, writes nothing and raises no review. Raising the rung to propose is a change of the policy
  document and changes no code: the same run then writes suggestions beside the ratings (rating-suggestions.feature). A machine never writes a rating.

  Every scenario goes through the procedure runner's own entry point with the real procedure file, the site's real policy document and run records.
  Only the places the world is reached are stood in for: the site's Story index, the Story store and the quality decision (which has its own specification,
  story-quality-cyclotron.feature, with the real store, proof and gate).

  Background:
    Given a site backend with the published procedure "rate_items"
    And the automation "rate" runs that procedure
    And the automation is adopted as "rate"

  Scenario: At observe the run lists what it would rate and writes nothing
    Given the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story  | title                        | model says |
      | story-a | A routine release note       | 3          |
      | story-b | A measured look at evals     | 4          |
    When the daily wake arrives for the automation
    Then the run list shows "✓ Did it (proposed)"
    And the run proposes 2 ratings: "story-a" at 3 stars and "story-b" at 4 stars
    And every proposal has a reason
    And no rating was written
    And the run record counts 2 looked at and 0 written
    And the Story index was read only as the published head partition
    And the run record names the responsibility "rate", policy version 1 and the rung "observe"

  Scenario: At observe the gate is asked and says the agent would suggest the stars, the run lists the suggestion it would have made, and no review request is filed
    Given the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story  | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run record stores the gate's answer "would_do" for "ratings_suggest" needing the rung "propose"
    And the run lists "ratings_suggest" as what it would have done for "story-a" at 3 stars
    And the run lists no write
    And no review request is filed
    And no rating was written

  Scenario: A five from the model is listed as a candidate for a person and is never proposed
    Given the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story   | title                       | model says |
      | story-a | A routine release note      | 3          |
      | story-c | A landmark investigation    | 5          |
    When the daily wake arrives for the automation
    Then the run list shows "✓ Did it (proposed)"
    And the run proposes 1 rating: "story-a" at 3 stars
    And the run lists "story-c" as a five-star candidate for a person
    And no proposal in the run is for 5 stars
    And no rating was written

  Scenario: An answer that is not three, four or five is listed as unjudged and never becomes a rating
    Given the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
      | story-d | A thin announcement    | 2          |
    When the daily wake arrives for the automation
    Then the run proposes 1 rating: "story-a" at 3 stars
    And the run lists "story-d" as unjudged because "model_answer_invalid"

  Scenario: A Story a person rated is never looked at
    Given the policy sets "rate" to "observe"
    And the site has a published Story "story-e" a person rated 4 stars
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run proposes 1 rating: "story-a" at 3 stars
    And the model was asked about 1 Story
    And the run record counts 1 looked at and 0 written

  Scenario: A translation is judged through its source and is not listed on its own
    Given the policy sets "rate" to "observe"
    And the site has a published translation "story-a--es" of the Story "story-a"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run proposes 1 rating: "story-a" at 3 stars
    And the model was asked about 1 Story

  Scenario: An imported translation, which names only its language group, is not listed on its own
    Given the policy sets "rate" to "observe"
    And the site has a published imported translation "story-a--zh-Hans" of the Story "story-a" in "zh-Hans"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run proposes 1 rating: "story-a" at 3 stars
    And the model was asked about 1 Story

  Scenario: A day with nothing unrated ends nothing, with the reason
    Given the policy sets "rate" to "observe"
    And the site has a published Story "story-e" a person rated 4 stars
    When the daily wake arrives for the automation
    Then the run list shows "– Nothing to do (nothing_unrated)"
    And the model was asked about 0 Stories
    And no rating was written

  Scenario: The site's writing guidelines are read through the gate
    Given the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run record stores the gate's answer "allowed" for "guidelines_resolve"

  Scenario: A run that is out of time stops between Stories and says so
    Given the policy sets "rate" to "observe"
    And each model call takes 40 seconds and the run has 100 seconds left
    And the site has these published Stories nobody has rated
      | story   | title        | model says |
      | story-a | First story  | 3          |
      | story-b | Second story | 3          |
      | story-c | Third story  | 3          |
      | story-d | Fourth story | 3          |
    When the daily wake arrives for the automation
    Then the run proposes 2 ratings: "story-a" at 3 stars and "story-b" at 3 stars
    And the run record says it stopped because "deadline"
    And the model was asked about 2 Stories

  Scenario: A Story the decision makes no suggestion for is listed with the reason, and a day of none ends nothing
    Given the policy sets "rate" to "observe"
    And the decision makes no suggestion for "story-a" because "no_story_type"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run list shows "– Nothing to do (not_suggested)"
    And the run lists "story-a" as not suggested because "no_story_type"
    And no rating was written

  Scenario: A model that fails for every Story fails the run and rates nothing
    Given the policy sets "rate" to "draft"
    And the model service fails every call
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run list shows "✗ Failed (procedure_error)"
    And no rating was written

  Scenario: One Story the model fails on is listed and the rest are still judged
    Given the policy sets "rate" to "observe"
    And the model service fails for "story-b"
    And the site has these published Stories nobody has rated
      | story   | title                    | model says |
      | story-a | A routine release note   | 3          |
      | story-b | A measured look at evals | 4          |
    When the daily wake arrives for the automation
    Then the run proposes 1 rating: "story-a" at 3 stars
    And the run lists "story-b" as failed because "model_failed"

  Scenario: A site whose head stage index cannot be read fails the run and says so instead of scanning
    Given the policy sets "rate" to "observe"
    And the site has no head stage index
    When the daily wake arrives for the automation
    Then the run list shows "✗ Failed (procedure_error)"
    And the run's error says "head stage index"
    And no rating was written

  Scenario: The decision's model calls are paid for and the run says what they cost
    Given the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run record carries the usage of 1 model call by "gpt-6-luna"

  Scenario: An agent nobody adopted starts nothing and the model is never called
    Given the automation is not adopted
    And the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run list shows "– Nothing to do (not_adopted)"
    And the model was asked about 0 Stories
    And the Story index was not read

  Scenario: A rating agent whose rung is off starts nothing
    Given the policy sets "rate" to "off"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run list shows "– Nothing to do (rung_off)"
    And the model was asked about 0 Stories
    And the Story index was not read

  Scenario: A paused rating agent starts nothing and says why
    Given the policy sets "rate" to "observe"
    And an admin paused "rate" because "Checking the first proposals"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives for the automation
    Then the run list shows "– Nothing to do (paused)"
    And the model was asked about 0 Stories
    And the Story index was not read

  Scenario: A second wake with the same wake key does not run twice
    Given the policy sets "rate" to "observe"
    And the site has these published Stories nobody has rated
      | story   | title                  | model says |
      | story-a | A routine release note | 3          |
    When the daily wake arrives twice with the same wake key
    Then the second answer is a duplicate of the first run
    And the model was asked about 1 Story
    And the site holds one run record for that wake key
