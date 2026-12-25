Feature: The item-pages pass is done in parts, so no publish waits behind it
  When a change moves something every item page shows (the URL map, the
  navigation), a follow-up renders every item page again. On Machines on
  Machines that pass grew with the site, from about five minutes in early
  December to more than fifteen on 9 December, and fifteen minutes is all the
  page-building function may run. A function stopped by its timeout never lets
  go of the projection lease, so for the next half hour every publish found the
  site busy, failed twice and was dropped; and whoever took the lease next began
  by running the same pass, because the queue put it first, and was stopped
  again. Three articles stayed on their old versions for hours on 10 December
  although their publishes had been accepted.

  Now the pass stops when the function's time is nearly up, puts itself back in
  the queue with the last item it rendered, and lets go of the lease normally;
  the next part goes on from there. A change that arrives while the pass is
  going marks it to run once more from the start, so the part already done is
  kept and a busy site cannot keep the pass from ever finishing. Queued stories
  are built before the pass, and a story is started only when there is time to
  finish it.

  Scenario: A part that runs out of time lets go and the next part goes on where it stopped
    Given a site that keeps build records, with an item-pages pass waiting
    When the pass runs in a function with no time to spare
    Then the lease is let go normally
    And the pass waits in the queue to go on after the last item it rendered
    And a fresh function is asked to go on with it
    When that function runs with time to spare
    Then it goes on after that item and the pass is done

  Scenario: A busy item-only continuation ends without a failure and keeps its checkpoint for the next drain
    Given a site that keeps build records, with an item-pages pass waiting
    When the pass runs in a function with no time to spare
    And its continuation meets a lease held by an interactive render
    Then the busy continuation is no failure and the checkpoint remains queued
    When the same continuation is asked for again after the lease clears
    Then it goes on after that item and the pass is done
    And the continuation used the same job without queueing another task

  Scenario Outline: A busy drain never retries if the queue already includes other work
    Given a site that keeps build records, with an item-pages pass waiting
    When the pass runs in a function with no time to spare
    And the queue also has a <work>
    And its continuation meets a lease held by an interactive render
    Then the normal short busy result leaves the queue alone

    Examples:
      | work         |
      | Story        |
      | deploy shell |

  Scenario Outline: A change while waiting does not redeliver the drain for the old checkpoint
    Given a site that keeps build records, with an item-pages pass waiting
    When the pass runs in a function with no time to spare
    And the durable queue <change> during the first lease wait
    Then the normal short busy result leaves the queue alone

    Examples:
      | change                   |
      | adds a Story             |
      | empties                  |
      | moves to a new checkpoint |

  Scenario Outline: A busy drain without an item-pages pass keeps its ordinary behavior
    Given a site that keeps build records without an item-pages pass
    And its queue contains <work>
    When its continuation meets a lease held by an interactive render
    Then the normal short busy result leaves the queue alone

    Examples:
      | work         |
      | nothing      |
      | a Story      |
      | a deploy shell |

  Scenario: A lone item-pages job without a checkpoint is not a continuation
    Given a site that keeps build records, with an item-pages pass waiting
    When its continuation meets a lease held by an interactive render
    Then the normal short busy result leaves the queue alone

  Scenario: A change during the pass makes it run once more from the start
    Given a site that keeps build records, with an item-pages pass waiting
    When the pass runs in a function with no time to spare
    And a publish asks for the pass again while it waits part way
    Then no second pass is started
    When the pass is finished
    Then it waits in the queue to run again from the first item
    When that function runs with time to spare
    Then the pass is done after a part from where it stopped and one whole pass

  Scenario: Queued stories are built before the item-pages pass
    Given a site that keeps build records, with an item-pages pass waiting
    And a story queued after it
    When the queue is built
    Then the story is built first and the pass after it

  Scenario: The queue starts no story it has no time to finish
    Given a site that keeps build records where a story takes five minutes to build
    And three stories published, the second and third queued behind the first
    When the first story's build runs in a fifteen-minute function
    Then it builds the first two stories and leaves the third queued
    And a fresh function is asked to go on with it

  Scenario: The pass's own task builds the stories already queued before it
    Given a site that keeps build records, with an item-pages pass waiting
    And a story queued after it
    When the pass's own task runs
    Then the story is built first and the pass after it

  Scenario: A part that fails is asked for again as the pass
    Given a site that keeps build records, with an item-pages pass waiting
    And the next item-pages part fails
    When the queue is built
    Then the pass is asked for again as an item-pages task, never as a story
