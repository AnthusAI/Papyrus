Feature: The Section decide path asks the engine for the Section selector alone, so a site with many Sections decides within the engine's request budget
  The cyclotron engine decides every classifier of a definition in one request, and one request may not exceed a fixed size: every primed example of every
  classifier counts against it. A site with ten Sections has ten binary section-fit classifiers and a selector, and the automatic Section needs only the
  selector's answer and confidence. The engine's way to partition classifiers is a definition of its own, so the site cyclotron that teaches and decides holds
  the selector alone, and the binary fit classifiers belong to the proof that asks for them, each in a request of its own. The proof, teaching and deciding all
  build the selector's request from the same definition, so the proof measures what decide does. The engine's limit is never raised or bypassed. Everything here
  is synthetic: an in-memory data client and a scripted model that composes the engine's own request, with no live model call.

  Scenario: A site with ten Sections and bounded teaching decides a Reference within the engine's budget
    Given a site with ten Sections whose people placed 300 References
    When the site cyclotron is taught and a pending Reference is decided
    Then the Reference is decided with no warning
    And every request the model received was within the engine's request budget
    And the cyclotron decided with the Section selector alone

  Scenario: The proof, teaching and deciding share one request shape
    Given a site with ten Sections whose people placed 300 References
    When the Section plan for deciding and the Section plan for proving the selector are built
    Then both hold the Section selector alone with the same rubric
    And the plan for proving the fit classifiers holds a binary classifier per Section, each proved in a request of its own
