Feature: A draft is shown the way its channel will show it, next to the checks that apply to that channel
  Each network has its own craft, so one surface for editing does not fit them all. The editor and the command line ask the same question of a Delivery: show these words the way the
  channel will show them, and tell me every check that applies. X shows the post's weight against its limit and the card its link makes. Email shows the subject and the line a reader
  sees before opening the message. A channel with no rendering of its own shows the words with their line breaks and says it has no preview. The checks are the rule files of the
  publication's writing guidelines that are scoped to the Delivery's channel (channel/x, channel/linkedin, channel/email): a rule a program can decide (a word to avoid, a pattern, a
  length) is decided, a rule that needs judgement is named and never guessed at, and a finding at error severity fails the draft while a warning does not. The words may be the saved
  version, an older version, or words the editor has typed and not saved: previewing never saves, sends or spends. The command line gives the answer the editor gets.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-11-17T09:00:00Z"
    And the Story "slow-water" is at version 3
    And the writing guidelines hold these rule files
      | name           | severity | scope         | avoid      | max length |
      | plain-claims   | error    | publication   | we believe |            |
      | short-hook     | warn     | channel/x     |            | 60         |
      | no-hashtags-x  | error    | channel/x     | #breaking  |            |
      | subject-line   | error    | channel/email |            | 40         |
      | tone-judgement | warn     | publication   |            |            |

  Scenario: X shows its weight against the limit and the card its link makes
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                                                          |
      | x       | handle-1 | soft     | Slow water is on shelves. https://machines.example/slow-water |
    When the person "ellie" previews the Delivery "x" "handle-1"
    Then the preview shows the X weight "49 of 280"
    And the preview shows the card for the link "https://machines.example/slow-water"
    And the preview check "length" passed
    And the preview wrote nothing

  Scenario: A post over X's limit fails its length check and says by how much
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    When the person "ellie" previews the unsaved words "A long way to say very little about slow water, repeated until it no longer fits. A long way to say very little about slow water, repeated until it no longer fits. A long way to say very little about slow water, repeated until it no longer fits. A long way to say very little about slow water, repeated until it no longer fits." for the Delivery "x" "handle-1"
    Then the preview check "length" failed saying "Too long for X by"
    And the preview did not pass

  Scenario: Only the rules scoped to the channel apply to it
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    When the person "ellie" previews the Delivery "x" "handle-1"
    Then the preview applies the rule "plain-claims"
    And the preview applies the rule "short-hook"
    And the preview does not apply the rule "subject-line"

  Scenario: A rule at error severity fails the draft and a warning does not
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    When the person "ellie" previews the unsaved words "We believe slow water is on shelves, and it is the most important thing to say today." for the Delivery "x" "handle-1"
    Then the preview finds "we believe" at severity "error" from the rule "plain-claims"
    And the preview finds "the limit is 60" at severity "warn" from the rule "short-hook"
    And the preview check "rules" failed saying "plain-claims"
    And the preview did not pass

  Scenario: A warning alone shows and does not fail the draft
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    When the person "ellie" previews the unsaved words "Slow water is on shelves, and the tide tables are out for the whole of the coming week." for the Delivery "x" "handle-1"
    Then the preview finds "the limit is 60" at severity "warn" from the rule "short-hook"
    And the preview check "rules" passed
    And the preview passed

  Scenario: A rule that needs judgement is named and not guessed at
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    When the person "ellie" previews the Delivery "x" "handle-1"
    Then the preview says the rule "tone-judgement" needs judgement

  Scenario: Email shows the subject and the line a reader sees before opening it
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with an "email" Delivery for "site-one" under "soft" review drafted as
      """
      ## [Slow water](https://machines.example/slow-water)

      A look at the tide tables.

      Read it.
      """
    When the person "ellie" previews the Delivery "email" "site-one"
    Then the preview shows the email subject "Slow water" and the preview line "A look at the tide tables."
    And the preview applies the rule "subject-line"
    And the preview does not apply the rule "short-hook"

  Scenario: A channel with no rendering of its own shows the words with their line breaks
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with an "linkedin" Delivery for "page-one" under "soft" review drafted as
      """
      Slow water.

      On shelves now.
      """
    When the person "ellie" previews the Delivery "linkedin" "page-one"
    Then the preview shows the words with their line breaks and says it has no preview of its own

  Scenario: Words typed and not saved are previewed and nothing is written
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    When the person "ellie" previews the unsaved words "Slow water has landed." for the Delivery "x" "handle-1"
    Then the preview is of words that were not saved
    And the preview shows the X weight "22 of 280"
    And the preview wrote nothing
    And the Delivery "x" "handle-1" is at version 1

  Scenario: An older saved version can be previewed after a newer one was saved
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    And the person "ellie" saves version 1 of the Delivery "x" "handle-1" with the words "Slow water has landed."
    When the person "ellie" previews version 1 of the Delivery "x" "handle-1"
    Then the preview is of version 1
    And the preview shows the X weight "25 of 280"

  Scenario: A Delivery with no words yet has nothing to show
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with an "x" Delivery for "handle-1" under "soft" review that has no words yet
    When the person "ellie" previews the Delivery "x" "handle-1"
    Then the preview is refused as "invalid_input"

  Scenario: The command line gives the answer the editor gets
    Given the decision "story-published:slow-water" of kind "story_published" is made for the Story "slow-water" with these Deliveries
      | channel | account  | approval | text                      |
      | x       | handle-1 | soft     | Slow water is on shelves. |
    When a person previews the unsaved words "We believe slow water has landed." for the Delivery "x" "handle-1" from the command line
    Then the command line gave the door's answer and exited cleanly
