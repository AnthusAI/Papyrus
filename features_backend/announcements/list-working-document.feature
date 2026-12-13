Feature: One working document per list: an issue Story or the Delivery
  A periodic list names the document its issue is written in. A list whose working document is a Story gets one issue Story per period, on the board all period: the machine
  fills its slots as Stories qualify, editors steer it in the Story editor, and the email Delivery is rendered from the Story version an admin approved, so the words exist once
  and cannot drift. A list whose working document is the Delivery keeps its own text versions and makes no Story and no archive page. Both are filled by the one assembler, with
  the same blocks, pins and removal records. A Story working document is opt-in per list: nothing changes for a list until its settings say so.

  Scenario: A Story list makes one issue Story for the period and a retry makes no second one
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    When the assembler runs
    And the assembler runs
    Then there is exactly one issue Story for the period, a draft on the board
    And the working document holds "tide-tables"

  Scenario: A Delivery list makes no Story
    Given a weekly list whose working document is the "delivery"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    When the assembler runs
    Then there is no issue Story
    And the working document holds "tide-tables"

  Scenario Outline: A pinned slot survives a refill
    Given a weekly list whose working document is the "<document>"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    And the assembler runs
    And the editor "ada" rewrites the issue slot of "tide-tables" as "Ada's own words about the tides."
    When these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
      | slow-water  | 4     |
    And the assembler runs
    Then the working document holds "slow-water"
    And the working document slot of "tide-tables" still reads "Ada's own words about the tides." and is pinned

    Examples:
      | document |
      | story    |
      | delivery |

  Scenario Outline: A removed item is never added back
    Given a weekly list whose working document is the "<document>"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
      | slow-water  | 4     |
    And the assembler runs
    When the editor "ada" removes "slow-water" saying "off topic this week"
    And the assembler runs
    Then the working document does not hold "slow-water"
    And the working document records that "ada" removed "slow-water" because "off topic this week"

    Examples:
      | document |
      | story    |
      | delivery |

  Scenario: A removal needs a reason
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    And the assembler runs
    When the editor "ada" removes "tide-tables" saying " "
    Then the removal from the working document is refused for want of a reason
    And the working document holds "tide-tables"

  Scenario: The email is the Story, rendered
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    When the assembler runs
    Then the email Delivery reads what the issue Story reads
    And nobody can edit the Delivery's words as a Delivery

  Scenario: An issue with no entries cannot be approved
    Given a weekly list whose working document is the "story"
    And the issue Story for the period exists with no entries
    When the admin "ada" approves the issue
    Then the approval is refused because the issue Story has no entries

  Scenario: An edit after approval returns the issue to draft
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    And the assembler runs
    And the admin "ada" approves the issue
    When the editor "bo" saves the Story with the introduction "Bo's introduction."
    And the assembler runs
    Then the issue is a draft again, not approved
    And the email Delivery says "Bo's introduction."

  Scenario: The version an admin approved is the one that locks and goes
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    And the assembler runs
    And the admin "ada" approves the issue
    When the lock time comes
    Then the issue is locked at the approved version

  Scenario: An empty issue at its time is not sent and the admins are told
    Given a weekly list whose working document is the "story"
    And the issue Story for the period exists with no entries
    When the lock time comes
    Then nothing is locked and an admin is flagged that the issue is empty

  Scenario: After the send the issue Story is published
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    And the assembler runs
    And the admin "ada" approves the issue
    When the issue has been sent
    Then the issue Story is published once, on the approval of "ada"

  Scenario: An entry rated under the floor after approval is taken out and the issue returns to draft
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
      | slow-water  | 4     |
    And the assembler runs
    And the admin "ada" approves the issue
    When "slow-water" is rated 2 stars
    And the assembler runs
    Then the working document does not hold "slow-water"
    And the issue is a draft again, not approved
    And the working document records that the floor removed "slow-water"

  Scenario Outline: Two Stories of one source are one entry
    Given a weekly list whose working document is the "<document>"
    And these Stories qualify for the list
      | story             | stars |
      | tide-tables       | 4     |
      | tide-tables-again | 4     |
    And "tide-tables" and "tide-tables-again" are based on the same source
    When the assembler runs
    Then the working document holds "tide-tables"
    And the working document does not hold "tide-tables-again"
    And the list run left out "tide-tables-again", saying "a duplicate of tide-tables, which is in the issue"

    Examples:
      | document |
      | story    |
      | delivery |

  Scenario: A retired Story leaves the issue, even pinned
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
      | slow-water  | 4     |
    And the assembler runs
    When "slow-water" is retired
    And the assembler runs
    Then the working document does not hold "slow-water"
    And the working document records that "slow-water" was retired

  Scenario: A Story whose source twin an earlier issue sent is a duplicate across issues
    Given a weekly list whose working document is the "story"
    And the Story "tide-tables" is based on the Reference "reference-1"
    And the Story "tides-again" is based on the Reference "reference-1"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    And the assembler runs
    And the admin "ada" approves the issue
    And the issue has been sent and the Stories it carried are announced
    When these Stories qualify for the list
      | story       | stars |
      | tides-again | 4     |
    And the next period's assembler runs
    Then the list run left out "tides-again", saying "a duplicate of tide-tables, which an earlier issue sent"

  Scenario: A Story issue goes out through the announcements path with nothing of the plugin in it
    Given a weekly list whose working document is the "story"
    And these Stories qualify for the list
      | story       | stars |
      | tide-tables | 4     |
    And the assembler runs
    And the admin "ada" approves the issue
    When the lock time comes
    And the issue is handed to the email channel and the channel says it was sent
    Then the email channel received the Story's rendered words
    And the issue Story is published
    And the issue's Announcement announces "tide-tables"
