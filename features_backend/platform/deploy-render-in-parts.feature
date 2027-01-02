Feature: A deploy's render fits in the function and never holds the lease past it
  A deploy re-renders the site so a new theme or layout goes live. The
  page-building function did it in one run: every item page, then the static
  files and the listings. On Machines on Machines (about 2,000 items) that run
  passed the function's fifteen minutes on 10 December and was stopped with
  nothing written, so the new home page layout never went live, and because a
  stopped function runs no clean-up, the projection lease stayed held for its
  full half hour and every publish in that time was dropped.

  Now the function's deploy render writes the static files and the listing
  pages, which is what readers see first and reads only the site index, and
  queues the item-pages pass, which the build queue runs in parts that each end
  well inside the limit. A lease taken by the function expires at most thirty
  seconds after the invocation ends, however often it was renewed, so a
  function stopped by its timeout blocks the site for seconds, not half an hour.
  A command-line render, which has no such limit, still renders everything at
  once.

  Scenario: The deploy render writes the shell of the site and queues the item pages
    Given a site of four published stories with nothing stored
    When the function's deploy render runs
    Then every listing page and static file is written
    And no item page is written by the deploy render itself
    And the item-pages pass is queued for the build queue, with one drain asked for

  Scenario: A lease taken in the function expires with the invocation
    Given a projection lease taken by a function invocation with fifteen minutes left
    When the invocation is stopped by its timeout without letting go
    Then another projection can take the lease thirty seconds after the invocation's end
    And renewing the lease never moved its expiry past that point
