Feature: Find a Papyrus Reference that adds something to an X discussion
  An editor supplies safe-to-share References, context-specific search terms, and the point each source supports.
  The pilot finds places to review, not instructions to post. Nothing posts or replies.

  Scenario: An editor sees one strongest candidate per thread and a link suitable for sharing
    When I run the Opportunities command against a saved search with duplicate replies and an already cited source
    Then the review queue has two opportunities with their exact target, original source, and contribution
    And the run counts five read posts and does not follow the next page

  Scenario: The read budget is too small for a minimum-sized request
    When I run the Opportunities command with a maximum of nine reads
    Then the command refuses without searching

  Scenario: No post matches what the newsroom can contribute
    When I run the Opportunities command against a saved search with only an unrelated post
    Then the review queue is empty

  Scenario: Live discovery uses only an authenticated GET and does not follow pagination
    When I run the live Opportunities command with a fake X transport
    Then it requests one Recent Search page of ten posts by GET and never sends a post

  Scenario: An observed reply can rule out an otherwise relevant thread
    When I replay a search where a different result page contains a reply already making the point
    Then that conversation is omitted even though the root would have matched
    And no page beyond the capture was fetched

  Scenario: Evidence beats keyword count without mistaking a recent reply for an old root
    When I replay a search containing a recent reply to an older root and a keyword-only match
    Then the first candidate identifies the exact reply and the separate root
    And the candidate notes only partial coverage and no live check

  Scenario: Existing editor decisions suppress suggestions only in the current site
    When I rank the same captured thread in two publications with separate decision sets
    Then the dismissed conversation is absent for the first publication only

  Scenario: A search result without a conversation identity is not a candidate
    When I replay a matching post without a conversation ID
    Then the review queue is empty

  Scenario Outline: A repeated source and a repeated point are not the same thing
    When I replay the Renton reporting example with a captured reply about <reply>
    Then the new suggestion remains for editorial review and source already linked is <linked>
    And reply coverage is partial and may miss paraphrases

    Examples:
      | reply                            | linked |
      | a separate finding in the report | yes    |
      | the same point in other words    | no     |
