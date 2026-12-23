Feature: A vote is recorded on the Reference, not in a Message
  Messages come only from people. A vote (accept, reject, archive or reopen) used to write a
  reference_curation Message and a comment relation. The Reference already holds the status, who set
  it, when and the note, so the rest of the vote's details now sit beside them, and a Reference keeps
  only its latest vote. The Cyclotron learns from those fields.

  Scenario: A vote records its details on the Reference and writes no Message
    Given a pending Reference in a corpus with an enabled Section
    When an agent rejects the Reference as "out_of_scope" saying "Wrong topic."
    Then the Reference update carries the status, the note and the reason code "out_of_scope"
    And the vote's actor kind on the Reference is "agent"
    And no Message and no relation were created

  Scenario: Accepting into a Section records the Section on the Reference
    Given a pending Reference in a corpus with an enabled Section
    When an agent accepts the Reference into that Section
    Then the vote's Section on the Reference is that Section
    And no Message and no relation were created

  Scenario: A later vote replaces the earlier one's details
    Given a Reference whose latest vote was a person's reject as "duplicate"
    When a person's accept without a reason is recorded on it
    Then the Reference's latest vote is an accept with no reason code

  Scenario Outline: The Cyclotron learns only from a person's vote
    Given a Reference with an accepted status and a latest vote by "<actor>"
    When its Cyclotron label is read from the vote
    Then the label is "<label>"

    Examples:
      | actor     | label   |
      | human     | include |
      | agent     | none    |
      | cyclotron | none    |
      | rule      | none    |
      | catalog   | none    |

  Scenario Outline: Whether a vote is a person's comes from the recorded actor kind, never from the name on it
    Given an accepted Reference voted by "<label>" with the recorded actor kind "<kind>" and the delegation <delegation>
    When the vote is classified
    Then the vote is a "<standing>" vote

    Examples:
      | label                        | kind      | delegation                                                       | standing |
      | Papyrus content CLI          | human     | none                                                             | person   |
      | Ryan via TI-c46828 E2E agent | human     | none                                                             | person   |
      | Maya                         | human     | {"delegationId": "curation-delegation-1", "relayedBy": "Claude"} | person   |
      | Claude                       | agent     | {"onInstructionOf": "user:sub-1", "instruction": "Accept it."}   | person   |
      | Claude                       | agent     | {"onInstructionOf": "user:sub-1"}                                | machine  |
      | Claude                       | agent     | {"instruction": "Accept it."}                                    | machine  |
      | ChatGPT                      | agent     | none                                                             | machine  |
      | Ryan via TI-c46828 E2E agent | agent     | none                                                             | machine  |
      | auto:cyclotron               | cyclotron | none                                                             | machine  |
      | auto:rule                    | rule      | none                                                             | machine  |
      | biblicus-import              | catalog   | none                                                             | machine  |

  Scenario Outline: An old vote with no recorded actor kind is a machine's only when it carries the system's own machine label
    Given a <status> Reference voted by "<label>" with no recorded actor kind
    When the vote is classified
    Then the vote is a "<standing>" vote

    Examples:
      | status   | label                        | standing     |
      | accepted | auto:cyclotron               | machine      |
      | accepted | auto:rule                    | machine      |
      | accepted | auto:linked                  | machine      |
      | accepted | papyrus-monitoring-worker    | machine      |
      | accepted | Ryan via TI-c46828 E2E agent | unclassified |
      | accepted | Papyrus content CLI          | unclassified |
      | rejected | ChatGPT                      | unclassified |
      | rejected | editor@example.test          | unclassified |
      | pending  | papyrus-monitoring-worker    | machine      |
      | pending  | editor@example.test          | machine      |

  Scenario: A vote with no recorded actor kind is left out of the tally and counted
    Given an accepted Reference voted by "Ryan via TI-c46828 E2E agent" with no recorded actor kind
    When the votes are tallied
    Then the tally has 0 person votes and 1 unclassified

  Scenario: A Reference nobody voted on teaches nothing
    Given a Reference with an accepted status and no recorded vote
    When its Cyclotron label is read from the vote
    Then the label is "none"

  Scenario Outline: A person's rejection teaches the negative label only for a scope reason
    Given a Reference rejected by a person with the reason "<reason>"
    When its Cyclotron label is read from the vote
    Then the label is "<label>"

    Examples:
      | reason          | label   |
      | out_of_scope    | exclude |
      | policy_exclusion | exclude |
      | duplicate       | none    |

  Scenario: The scope-training export reads the reason from the Reference
    Given a Reference rejected by a person with the reason "out_of_scope"
    When the scope-training export is built
    Then the export labels the Reference as out of scope with the reason "out_of_scope"

  Scenario: The backfill copies the latest old vote onto each Reference
    Given References with old curation Messages: a person's accept, an agent's reject and a Reference never voted on
    When the vote backfill runs as a dry run
    Then the vote backfill plans 2 References and writes nothing
    When the vote backfill runs for real
    Then the person's accept and the agent's reject are recorded on their References
    And the Reference never voted on is left alone

  Scenario: A person's instruction is recorded on an agent's earlier votes without changing them, and can be undone
    Given 3 saved agent votes made through a person's sign-in with no recorded instruction
    When the instruction is recorded as a dry run
    Then the dry run plans 3 votes and writes nothing
    When the instruction is recorded for real
    Then all 3 votes count as that person's, and their status, reason and author are unchanged
    When the saved list is undone
    Then all 3 votes are agent votes again with no recorded instruction

