Feature: Reader proposals run on the caller's own sign-in from the command line and the hosted tools
  The eight verbs of work item A11 (file, list, show, move, approve, decline, override and pin) run their existing function through the one registered command, on the
  caller's own client, with no AWS call. An editor may use seven of them; overriding the community's vote is for the admin group. A caller below the stated role is refused
  with one plain message, and the record of who acted names the person.

  Scenario: Listing proposals answers the same on the command line and the hosted tools
    Given an A11 site that holds a draft and a proposal in editor review
    When an A11 editor runs "readers list-proposals" from the command line and from the hosted tools
    Then both A11 answers are the same and name "proposal-2"

  Scenario: An editor approves a proposal in editor review
    Given an A11 site that holds a draft and a proposal in editor review
    When an A11 editor runs "readers approve-proposal" for "proposal-1" from the hosted tools
    Then the A11 proposal "proposal-1" is in the state "approved"
    And no A11 AWS call was made

  Scenario: An editor files a proposal with its text
    Given an A11 site that holds a draft and a proposal in editor review
    When an A11 editor files a "rename" proposal titled "Rename it" with the text "Because." from the hosted tools
    Then the A11 site holds a new draft proposal with the text "Because."

  Scenario: An editor is refused the override
    Given an A11 site that holds a draft and a proposal in editor review
    When an A11 editor runs "readers override-proposal" for "proposal-1" from the hosted tools
    Then the A11 call is refused as a verb for the admin group and nothing is sent to the site

  Scenario: An admin overrides the community's vote
    Given an A11 site that holds a draft and a proposal in editor review
    When an A11 admin runs "readers override-proposal" for "proposal-1" from the hosted tools
    Then the A11 proposal "proposal-1" is in the state "overridden_by_editor"
