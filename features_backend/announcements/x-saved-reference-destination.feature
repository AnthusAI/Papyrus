Feature: Read saved X links only after verifying the Reference library
  A publication can name its Reference library independently of the site. Verify the configured canonical library before spending from the X allowance, so a wrong destination neither costs the editor nor receives their links.
  Saving or liking a post on the publication's own X account is a person choosing the link, so the new Reference is accepted with a human vote in its
  curation provenance (who: the X account; why: bookmarked or liked), and no Cyclotron prediction of whether a person would accept it is asked for
  (Ryan, 2026-12-10). It arrives as a bare address, so it is queued once, enrich-only, in the router's lane, which captures the page and writes its real
  title, summary and preview (reference_prediction_queue.py).

  Scenario: A dedicated newsroom's library has a name of its own
    Given a saved-X monitor with a verified canonical library that differs from the publication name
    When the shared saved-X worker runs once
    Then the public link is accepted into the configured library
    And the new Reference records that a person chose it
    And the new Reference is queued once for its enrichment and never for a prediction

  Scenario: The configured library is not the newsroom's canonical library
    Given a saved-X monitor with the wrong configured library
    When the shared saved-X worker runs once
    Then the worker refuses the destination before reserving or reading from X
    And nothing is queued for enrichment
