Feature: allowed-changes.json cannot change without a person's recorded word
  The second hard stop of the interim safety layer. Every entry of infra/pipeline/allowed-changes.json that was not there on 2026-12-12 must have a matching
  entry in infra/pipeline/allowed-changes-approvals.json naming the change, the person who approved it, the date and their quote. A test fails otherwise, in
  the hosted python check and in scripts/ci-local. The approvals file is edited only on a person's word, and AGENTS.md says so.

  Scenario: An entry with no approval fails the test
    Given allowed-changes.json lists a Remove of "Gone" in the stack "s" that was not there on 2026-12-12
    And the approvals file has no entry for it
    Then the approval check lists it as unapproved

  Scenario: A complete approval covers the entry
    Given the approvals file names that change, a person, a date and a quote
    Then the approval check lists nothing

  Scenario: An approval with no person, no date or no quote does not count
    Given an approval that leaves out the person, or has no real date, or has an empty quote
    Then the approval check still lists the entry as unapproved

  Scenario: The entries in the repository today are covered
    Then every entry of the real allowed-changes.json is in the 2026-12-12 baseline or approved
