Feature: Topic sets as drafts run on the caller's own sign-in from the command line and the connector
  Creating a draft topic set, adding, updating and archiving its topics, promoting it, reviewing a proposal and the four exports run their existing functions on the caller's
  token, with no AWS credentials. An editor may run everything except promoting a draft and reviewing a proposal, which are for the admin group.

  Scenario: An editor creates a draft of the current topic set
    Given an A13 site whose acting group is "editor" holds one current topic set with two topics
    When the A13 person runs "knowledge topics create-draft" from the set "set-1" titled "Topics draft"
    Then the A13 answer says the draft "topics-draft-v2" holds 2 topics
    And the A13 site wrote the draft and no AWS service was reached

  Scenario: An editor is refused promoting a draft and an admin replaces the current set
    Given an A13 site whose acting group is "admin" holds one current topic set with two topics
    When the A13 person runs "knowledge topics create-draft" from the set "set-1" titled "Topics draft"
    And the A13 person promotes the draft "topics-draft-v2" as an "editor"
    Then the A13 call is refused with a message that names the admin group
    When the A13 person promotes the draft "topics-draft-v2" as an "admin"
    Then the A13 answer says the draft "topics-draft-v2" is current

  Scenario: An export comes back as a file in the answer
    Given an A13 site whose acting group is "editor" holds one current topic set with two topics
    When the A13 person exports the set "set-1" as a category set
    Then the A13 answer holds a file that lists "alpha"
