Feature: A person assembles a list's coming issue now, as a draft
  The assembler fills a list's coming issue when a Story goes live or is rated, after the site's quiet window. A person who wants an issue to look at, or to try the assembly rules, does not
  wait for that: papyrus announcements lists assemble LIST runs the same assembler for that one list, at the rung draft. It makes the coming issue's Announcement and a draft email Delivery,
  fills it from the Stories that qualify, and says the issue's entries, the Stories it left out and why, and the Delivery's id. It never approves, locks or sends: a person releases the draft.

  Background:
    Given a site with the weekly list "weekly" sent on Mondays at 04:00 in "America/New_York" and these Stories rated by a person
      | story       | stars | published            | title       | dek                     |
      | tide-tables | 5     | 2026-12-12T10:00:00Z | Tide tables | The new tables are out. |
      | slow-water  | 3     | 2026-12-11T10:00:00Z | Slow water  | A river on a schedule.  |
      | old-maps    | 4     | 2026-11-01T10:00:00Z | Old maps    | Maps nobody had seen.   |
    And the assembling clock reads "2026-12-13T15:00:00Z"

  Scenario: It makes the draft issue and says what it made
    When a person assembles the list "weekly"
    Then the answer names the issue "roundup:weekly:2026-W51" and a Delivery
    And the answer lists the entries "Tide tables" then "Slow water", each machine-written and not pinned
    And the answer says nothing was sent
    And the Delivery is a draft email that needs hard approval from a person

  Scenario: The first issue reads the list's own week, not the whole archive
    When a person assembles the list "weekly"
    Then the issue does not hold the Story "old-maps"

  Scenario: Running it again adds nothing and says why each Story stayed out
    Given a person assembles the list "weekly"
    When a person assembles the list "weekly"
    Then the answer says nothing was new
    And the answer leaves out "tide-tables", saying "already in the issue"

  Scenario: A person's rewrite of an entry is not changed by a second run
    Given a person assembles the list "weekly"
    And the editor "ada" rewrites the entry "tide-tables" as "Ada's own words about the tables."
    When a person assembles the list "weekly"
    Then the entry "tide-tables" still reads "Ada's own words about the tables."

  Scenario: A list whose own rung is below draft only says what it would add
    Given the list "weekly" has its own rung "observe"
    When a person assembles the list "weekly"
    Then the answer writes no issue and says it would add "tide-tables" and "slow-water"

  Scenario: An every-item list has no issue to assemble
    Given the site also has the every-item list "stories"
    When a person assembles the list "stories"
    Then the command is refused, saying the list is an every-item list

  Scenario: A list the site does not have is refused
    When a person assembles the list "monthly"
    Then the command is refused, saying monthly is not a list of this site

  Scenario: A busy week is read in batches, and only the Stories that can be in the issue are read at all
    Given the site also has 40 Stories rated 3 stars, 15 translations of them and 15 Stories rated 2 stars, all published on "2026-12-12T09:00:00Z"
    When a person assembles the list "weekly" and the requests are counted
    Then the answer adds 42 Stories to the issue
    And the published copies of 42 Stories were asked for in 2 requests, none one at a time
    And the versions of 42 Stories were asked for in 2 requests, none one at a time
    And no translation and no Story under the three-star floor was read

  Scenario: An issue cut for size points to its landing page, made as a draft
    Given the site also has 80 Stories rated 4 stars, 0 translations of them and 0 Stories rated 2 stars, all published on "2026-12-12T10:00:00Z"
    And the list "weekly" gives its issues landing pages of the type "issue" in the section "issues" and its email holds at most 10000 bytes
    When a person assembles the list "weekly"
    Then the issue's last block points to the issue's landing page and says how many Stories did not fit
    And the landing page is a draft Story that lists the Stories left out for size

  Scenario: An issue that fits has no closing block
    Given the list "weekly" gives its issues landing pages of the type "issue" in the section "issues" and its email holds at most 100000 bytes
    When a person assembles the list "weekly"
    Then the issue has no closing block
