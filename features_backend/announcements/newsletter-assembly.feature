Feature: A newsletter is assembled: slots fill as Stories qualify, editors curate, and pinned slots survive a refill
  An issue is not generated whole. It is the words of an email Delivery, and each Story in it is one slot: one block that links the Story's own page. The machine fills slots as
  Stories qualify during the week, and an editor curates: rewrites a blurb, reorders, swaps one Story for another, drops one, pins one. Each of those is a new version that names
  the version it replaced. A slot the machine filled is the machine's; a slot a person rewrote, added or pinned is theirs and a refill never changes it. A Story a person removed is
  remembered, with who, when and why, and a refill never adds it back to this issue. The floor outranks a pin: a Story rated under three stars is not in an issue. The words of the
  issue are in S3 and never on the catalog row. At the lock time the version a person approved goes, not a later
  refill of the machine's. Nothing here sends or reaches a model or the network.

  Background:
    Given an empty announcement catalog
    And the clock reads "2026-11-17T09:00:00Z"
    And the stories of the issue are "tide-tables, slow-water, deep-time, old-maps, new-charts"
    And the issue "roundup:weekly:2026-W46" has an email Delivery for "site-one" under "hard" review that begins with these words
      """
      This week in machines.
      """

  # --- slots fill as Stories qualify ---------------------------------------------------------------------------------------------------------------

  Scenario: Slots fill as Stories qualify, one block for each, owned by the machine
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.         |
    When the assembler refills the issue
    Then the refill added "tide-tables, slow-water"
    And the issue holds the slots "tide-tables, slow-water" in that order
    And the slot of "tide-tables" is the machine's and unpinned

  Scenario: A later refill adds only what is new
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    When these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.         |
    And the assembler refills the issue
    Then the refill added "slow-water"
    And the refill left out "tide-tables" because it is already in the issue
    And the issue holds the slots "tide-tables, slow-water" in that order

  Scenario: A refill that finds nothing new writes no new version
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    When the assembler refills the issue
    Then the refill added nothing and wrote no new version

  Scenario: An issue fills best rated first until its email is full, and the Stories that did not fit are left out for size
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
      | deep-time   | Deep time   | 3     | [{title}]({url}) Rocks, over a very long time.             |
    And the issue's email has room for exactly the first 2 of these Stories
    When the assembler refills the issue
    Then the refill added "tide-tables, slow-water"
    And the refill left out "deep-time" because it is the issue's email is full
    And the issue holds the slots "tide-tables, slow-water" in that order

  Scenario: A draft already over its size limit is rebuilt to fit, the worst ranked machine Story leaving first
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
      | deep-time   | Deep time   | 3     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    And the issue's email has room for exactly the first 2 of these Stories
    When the assembler refills the issue
    Then the refill trimmed "deep-time"
    And the refill left out "deep-time" because it is the issue's email is full
    And the issue holds the slots "tide-tables, slow-water" in that order

  Scenario: A Story rated up or down after it entered the issue moves to its new place
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
      | deep-time   | Deep time   | 3     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    When the Story "deep-time" is now rated 5 stars
    And the Story "tide-tables" is now rated 3 stars
    And the assembler refills the issue
    Then the issue holds the slots "deep-time, slow-water, tide-tables" in that order
    When the assembler refills the issue
    Then the refill added nothing and wrote no new version

  Scenario: An entry a person pinned keeps its place while the machine's entries are put in rating order around it
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
      | deep-time   | Deep time   | 3     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    And the person "Ellie" pins the slot of "slow-water"
    When the Story "deep-time" is now rated 5 stars
    And the Story "tide-tables" is now rated 3 stars
    And the assembler refills the issue
    Then the issue holds the slots "deep-time, slow-water, tide-tables" in that order
    And the slot of "slow-water" is the human's and pinned

  Scenario: An issue a person approved keeps its order when a rating changes
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
    And the assembler refills the issue
    When the Story "tide-tables" is now rated 3 stars
    And the assembler refills the issue as a person-approved issue that a machine does not trim
    Then the issue holds the slots "tide-tables, slow-water" in that order

  Scenario: A better rated Story takes the place of a lower rated one when the issue's email is full
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out, and they are long.    |
      | deep-time   | Deep time   | 3     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    And the issue's email has room for exactly the first 2 of these Stories
    When these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | slow-water  | Slow water  | 5     | [{title}]({url}) Water, slowly, and in some detail.        |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out, and they are long.    |
      | deep-time   | Deep time   | 3     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    Then the refill added "slow-water"
    And the refill trimmed "deep-time"
    And the refill left out "deep-time" because it is the issue's email is full
    And the issue holds the slots "slow-water, tide-tables" in that order
    When the assembler refills the issue
    Then the refill added nothing and wrote no new version

  Scenario: A newer Story takes the place of an older one with the same rating when the issue's email is full
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | deep-time   | Deep time   | 4     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    And the issue's email has room for exactly the first 2 of these Stories
    When these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly.                            |
      | deep-time   | Deep time   | 4     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    Then the refill added "slow-water"
    And the refill trimmed "deep-time"
    And the refill left out "deep-time" because it is the issue's email is full
    And the issue holds the slots "tide-tables, slow-water" in that order
    When the assembler refills the issue
    Then the refill added nothing and wrote no new version

  Scenario: An older Story never takes the place of a newer one with the same rating
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
    And the assembler refills the issue
    And the issue's email has room for exactly the first 2 of these Stories
    When these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
      | deep-time   | Deep time   | 4     | [{title}]({url}) Rocks.                                    |
    And the assembler refills the issue
    Then the refill left out "deep-time" because it is the issue's email is full
    And the issue holds the slots "tide-tables, slow-water" in that order

  Scenario: Only the newest version of an issue keeps its lists of Stories
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
    And the assembler refills the issue
    And the words for "slow-water" become "[Fast water](https://machines.example/slow-water) Water, quickly."
    When the assembler refills the issue
    Then only the newest version of the issue keeps its lists of Stories
    And the issue holds the slots "tide-tables, slow-water" in that order

  Scenario: A slot a person pinned is never trimmed, even when only people's slots would be left
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
      | deep-time   | Deep time   | 3     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    And the person "Ellie" pins the slot of "deep-time"
    And the issue's email has room for exactly the first 1 of these Stories
    When the assembler refills the issue
    Then the refill trimmed "slow-water, tide-tables"
    And the issue holds the slots "deep-time" in that order
    And the slot of "deep-time" is the human's and pinned

  Scenario: A Story a person moved is never trimmed, while one they left in place can be
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
      | deep-time   | Deep time   | 3     | [{title}]({url}) Rocks, over a very long time.             |
    And the assembler refills the issue
    And the person "Ellie" puts the slots in the order "deep-time, slow-water, tide-tables"
    And the issue's email has room for exactly the first 1 of these Stories
    When the assembler refills the issue
    Then the refill trimmed "slow-water"
    And the refill says the people's own slots are too big
    And the issue holds the slots "deep-time, tide-tables" in that order

  Scenario: A Story already in the issue is never reported as left out for size, even when its page has moved
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
    And the assembler refills the issue
    And the page of the Story "slow-water" has moved, so its address is no longer the one its slot links to
    And the issue's email has room for exactly the first 2 of these Stories
    When the assembler refills the issue
    Then the refill left out "slow-water" because it is already in the issue

  Scenario: A changed Story's entry is written again where it stands, and another Story's entry that links to it is left alone
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly.         |
    And the assembler refills the issue
    And the Story "tide-tables" links to the page of "slow-water"
    And the words for "tide-tables" become "[Tide tables](https://machines.example/tide-tables) They follow [the river](https://machines.example/slow-water)."
    And the assembler refills the issue
    When the words for "slow-water" become "[Fast water](https://machines.example/slow-water) Water, quickly."
    And the assembler refills the issue
    Then the refill updated "slow-water"
    And the words of the issue hold "They follow [the river](https://machines.example/slow-water)."
    And the words of the issue hold "Water, quickly."
    And the issue does not hold the words "Water, slowly."

  Scenario: An entry a person pinned keeps its words when its Story changes
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    And the person "Ellie" pins the slot of "tide-tables"
    When the words for "tide-tables" become "[New tables](https://machines.example/tide-tables) They were wrong."
    And the assembler refills the issue
    Then the refill added nothing and wrote no new version
    And the words of the issue hold "The tables are out."

  Scenario: An issue a person approved keeps its words when a Story changes
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    When the words for "tide-tables" become "[New tables](https://machines.example/tide-tables) They were wrong."
    And the assembler refills the issue as a person-approved issue that a machine does not trim
    Then the refill added nothing and wrote no new version

  Scenario: An issue a person approved is not trimmed
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
    And the assembler refills the issue
    And the issue's email has room for exactly the first 1 of these Stories
    When the assembler refills the issue as a person-approved issue that a machine does not trim
    Then the refill added nothing and wrote no new version
    And the issue holds the slots "tide-tables, slow-water" in that order

  Scenario: A dry run says what the refill would keep and take out and writes nothing
    Given these Stories qualify
      | story       | title       | stars | blurb                                                      |
      | tide-tables | Tide tables | 5     | [{title}]({url}) The tables are out, and they are long.    |
      | slow-water  | Slow water  | 4     | [{title}]({url}) Water, slowly, and in some detail.        |
    And the assembler refills the issue
    And the issue's email has room for exactly the first 1 of these Stories
    When the assembler checks a refill of the issue without writing
    Then the refill trimmed "slow-water"
    And the refill would keep "tide-tables"
    And the issue is still at the version it was

  Scenario: A draft of seventy-five long Stories is rebuilt to fit a 120 KB email, the lowest ranked leaving first
    Given an empty announcement catalog
    And the clock reads "2026-11-17T09:00:00Z"
    And the issue "roundup:weekly:2026-W46" has an email Delivery for "site-one" under "hard" review that begins with these words
      """
      This week in machines.
      """
    And 75 numbered Stories qualify, the first rated highest and each with a long blurb
    And the assembler refills the issue
    And the issue's email limit is 120000 bytes
    When the assembler refills the issue
    Then the refill kept at most 120000 bytes of email and left out the last Stories for being too big

  Scenario: A Story under the three-star floor is never added
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 2     | [{title}]({url}) The tables are out.    |
    When the assembler refills the issue
    Then the refill left out "tide-tables" because it is under the three-star floor
    And the issue holds no slots

  Scenario: A blurb whose link is neither the Story's page nor in the Story is left out
    Given these Stories qualify
      | story       | title       | stars | blurb                                                       |
      | tide-tables | Tide tables | 4     | [{title}]({url}) Read more at https://elsewhere.example/x. |
    When the assembler refills the issue
    Then the refill left out "tide-tables" because it is its link is not allowed
    And the issue holds no slots

  Scenario: The words of the issue are in S3 and the catalog row holds none of them
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    When the assembler refills the issue
    Then the catalog row of the issue holds none of "The tables are out." and its words are in S3

  # --- editors curate ------------------------------------------------------------------------------------------------------------------------------

  Scenario: An editor rewrites a blurb, and the slot is theirs and pinned
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    When the person "ellie" rewrites the slot of "tide-tables" as "[Tide tables]({url}) The tables are out, with a new column."
    Then the slot of "tide-tables" is the human's and pinned
    And the words of the issue hold "with a new column"

  Scenario: A rewrite with an invented link is refused and nothing changes
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    When the person "ellie" rewrites the slot of "tide-tables" as "[Tide tables]({url}) See https://elsewhere.example/y."
    Then the save was refused saying "https://elsewhere.example/y"
    And the issue is at version 2

  Scenario: An editor drops a Story, and a refill never adds it back
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.         |
    And the assembler refills the issue
    When the person "ellie" drops "tide-tables" from the issue saying "Off topic this week"
    And the assembler refills the issue
    Then the refill left out "tide-tables" because it is a person removed it from this issue
    And the issue holds the slots "slow-water" in that order
    And the issue remembers that "tide-tables" was removed by "ellie" because "Off topic this week" as excluded

  Scenario: Dropping a Story takes a reason
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    When the person "ellie" drops "tide-tables" from the issue without a reason
    Then the save was refused saying "A reason is needed"
    And the issue holds the slots "tide-tables" in that order

  Scenario: A Story an editor removes by deleting its block in an ordinary save is remembered too
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.         |
    And the assembler refills the issue
    When the person "ellie" saves the issue without the slot of "tide-tables"
    And the assembler refills the issue
    Then the refill left out "tide-tables" because it is a person removed it from this issue
    And the issue remembers that "tide-tables" was removed by "ellie" because "removed by an editor" as excluded

  Scenario: An editor swaps one Story for another in its place
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.         |
    And the assembler refills the issue
    When the person "ellie" swaps "tide-tables" for the Story "deep-time" with the blurb "[Deep time]({url}) Older than the tides." saying "The deep-time piece is better"
    Then the issue holds the slots "deep-time, slow-water" in that order
    And the slot of "deep-time" is the human's and pinned
    And the issue remembers that "tide-tables" was removed by "ellie" because "The deep-time piece is better" as excluded

  Scenario: An editor reorders the slots and each block that moved becomes theirs
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.         |
    And the assembler refills the issue
    When the person "ellie" puts the slots in the order "slow-water, tide-tables"
    Then the issue holds the slots "slow-water, tide-tables" in that order
    And the slot of "slow-water" is the human's and unpinned
    And the slot of "tide-tables" is the human's and unpinned

  Scenario: Reordering must name every Story once
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.         |
    And the assembler refills the issue
    When the person "ellie" puts the slots in the order "slow-water"
    Then the save was refused saying "Name every Story of the issue once"

  # --- pinned slots survive a refill --------------------------------------------------------------------------------------------------------------

  Scenario: A pinned slot stays exactly as written when the machine refills the rest
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    And the person "ellie" rewrites the slot of "tide-tables" as "[Tide tables]({url}) Our own words, kept."
    When these Stories qualify
      | story       | title       | stars | blurb                                           |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The machine's new blurb.       |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.                 |
    And the assembler refills the issue
    Then the refill added "slow-water"
    And the words of the issue hold "Our own words, kept."
    And the words of the issue do not hold "The machine's new blurb."
    And the slot of "tide-tables" is the human's and pinned

  Scenario: An editor pins a slot the machine filled
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    When the person "ellie" pins the slot of "tide-tables"
    Then the slot of "tide-tables" is the human's and pinned

  Scenario: The floor outranks a pin, and a Story rated up again may come back
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    And the person "ellie" pins the slot of "tide-tables"
    And the Story "tide-tables" is now rated 2 stars
    When the assembler refills the issue
    Then the refill took "tide-tables" out because it is under the three-star floor
    And the issue holds no slots
    When the Story "tide-tables" is now rated 4 stars
    And the assembler refills the issue
    Then the refill added "tide-tables"
    And the issue holds the slots "tide-tables" in that order

  # --- last issue's words --------------------------------------------------------------------------------------------------------------------------

  Scenario: A refill does not repeat last issue's blurb
    Given last week's issue was sent from the account "site-one" with these words
      """
      Last week in machines.

      [Tide tables](https://machines.example/tide-tables) The tables are out.
      """
    And these Stories qualify
      | story       | title       | stars | blurb                                           |
      | slow-water  | Slow water  | 4     | [{title}]({url}) The tables are out.            |
      | deep-time   | Deep time   | 4     | [{title}]({url}) Older than the tides.          |
    When the assembler refills the issue
    Then the refill left out "slow-water" because it is repeats the last issue
    And the refill added "deep-time"

  # --- the lock time sends the last approved assembly ---------------------------------------------------------------------------------------------

  Scenario: At the lock time the version a person approved goes, not the machine's newer refill
    Given the issue "roundup:weekly:2026-W47" has an email Delivery for "site-two" under "hard" review that begins with these words
      """
      This week in machines.
      """
    And these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    And the person "ellie" approves the issue
    And these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
      | slow-water  | Slow water  | 3     | [{title}]({url}) Water, slowly.         |
    And the assembler refills the issue
    Then the issue holds the slots "tide-tables, slow-water" in that order
    When the lock time of the issue is reached at "2026-11-18T09:00:00Z"
    Then the lock answered "locked" with version 2

  Scenario: A person's edit after the approval needs approving again, and nothing goes unseen
    Given these Stories qualify
      | story       | title       | stars | blurb                                   |
      | tide-tables | Tide tables | 4     | [{title}]({url}) The tables are out.    |
    And the assembler refills the issue
    And the person "ellie" approves the issue
    And the person "sierra" saves the issue with the intro "This week, edited."
    When the lock time of the issue is reached at "2026-11-18T09:00:00Z"
    Then the lock answered "waiting_for_person" and nothing was locked
