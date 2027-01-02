Feature: A Section set with more placed choices than the engine primes still proves, taught the way the live cyclotron is taught
  The automatic Section is proved by cross-validation: each fold is primed with the other folds' human Section choices and decides the held-out ones. The
  cyclotron engine bounds priming, to 200 examples per classifier and to one request of a fixed size, so a site with hundreds of placed choices cannot prime a
  fold with all of them. Teaching the live cyclotron and priming a proof fold choose through one rule, so the proof measures the cyclotron that runs: stratified
  by Section so every Section stays represented, newest choice first within a Section, and never past either engine bound. The bound is never raised. Everything
  here is synthetic: an in-memory data client and a scripted model, with no live model call.

  Scenario: A Section set with more than 200 placed choices proves, each fold primed within the bound
    Given a site whose people placed 160 References in Security and 120 in Cloud
    When the Section selector is proved with five folds
    Then the proof ends proven with 280 held-out decisions
    And every fold's teaching pool is larger than the engine's priming bound
    And every fold is primed with at least one and at most 200 choices, from both Sections

  Scenario: The shared rule keeps every Section represented and prefers the newest choices
    Given 300 placed choices in one Section, 30 in another and one old choice in a third
    When the shared rule chooses what primes a classifier
    Then exactly 200 are chosen
    And all three Sections are represented
    And the smaller Section keeps all its choices and the largest keeps its newest
    And choosing again from the same choices in another order gives the same 200

  Scenario: Teaching the live cyclotron primes the same bounded selection
    Given a site whose people placed 260 References in Security and Cloud
    When the site cyclotron is taught
    Then no warning says priming is bounded
    And every classifier is primed with the same choices, within the engine's bound, from both Sections
