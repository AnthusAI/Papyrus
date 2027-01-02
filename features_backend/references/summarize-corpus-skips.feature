Feature: Summarising a corpus skips a Reference without text and reports it
  `papyrus references summarize-corpus` writes a summary for every accepted Reference that has none. A Reference whose text this
  machine cannot read is a fact about that Reference, not a fault of the run. It is recorded as skipped with its reason, the run carries
  on, and the answer counts the skips by reason. A Reference whose summary fails for any other reason is recorded as failed with the
  error, and the command then exits non-zero; an honest skip alone exits zero. The accepted Machines on Machines References are read from
  the curation-status index, not by listing the whole corpus and discarding the pending and rejected rows.

  Scenario: A Reference without text is skipped and the run goes on
    Given an accepted corpus of three References where the second has no source text
    When the corpus is summarised
    Then the first and third are summarised
    And the second is reported as skipped with the reason "no_source_text"
    And the answer counts one skip by reason and no failure
    And the command exits zero

  Scenario: A failed summary is counted and the command exits non-zero
    Given an accepted corpus of two References where the model fails on the second
    When the corpus is summarised
    Then the first is summarised
    And the second is reported as failed with the error
    And the command exits non-zero

  Scenario: Accepted References are read by index and a held summary is not redone
    Given an accepted corpus of three References where the first already holds a summary
    When the corpus is summarised
    Then only the curation-status index of the accepted partition is read
    And the first is not summarised again
