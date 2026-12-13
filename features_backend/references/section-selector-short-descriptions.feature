Feature: The Section selector describes each Section briefly, so its request fits the engine whatever the editorial guidance weighs
  The cyclotron engine refuses one decision request over about 32,000 bytes, and every primed example goes into each request. The editorial guidance of a ten-Section
  site (every Section's mission, policy, assignment guidance and kill criteria) alone weighs about 15 KB, so the Section selector does not carry it. Its rubric is one
  short description per Section: the title and the first sentence of the mission, cut deterministically with no model call. That one rubric is what teaching, the
  proof and deciding all send, so the proof measures the request decide builds. Everything here is synthetic: a scripted model and an in-memory data client.

  Scenario: A ten-Section site's selector request, built as decide builds it, fits the budget with the bounded examples
    Given a ten-Section site whose editorial guidance is long and whose people placed 300 References
    When the ten-Section site cyclotron is taught
    And the selector's decision request is built exactly as decide builds it
    Then the request is within the engine's byte budget
    And the request is primed with more than 20 examples from several Sections
    And the request carries no editorial guidance beyond the short Section descriptions

  Scenario: The proof measures the same request
    Given a ten-Section site whose editorial guidance is long and whose people placed 300 References
    When the ten-Section site cyclotron is taught
    And the selector's decision request is built exactly as decide builds it
    Then the proof's measured rubric is the rubric the request carries

  Scenario: A Section is described by its title and the first sentence of its mission
    Given a Section whose mission runs to several long sentences
    When the Section is described for the selector
    Then the description starts with the title and holds only the first sentence, cut within 200 characters
