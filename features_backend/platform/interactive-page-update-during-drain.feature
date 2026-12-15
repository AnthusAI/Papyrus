Feature: A person's single-page update gets a fair turn while the post-deploy drain runs
  After a deploy the page-building function drains a queue of page builds, and it
  held the projection lease for the whole invocation, then asked for a fresh drain
  the moment it let go. A single-page update (system pages update-live, stories
  page refresh) polled for a gap between holders that was never there, so on
  Machines on Machines it failed for hours on 15 December and the steganography
  page could not be updated all day.

  Now an interactive update that finds the lease held stands in line: it leaves a
  short-lived waiting marker beside the lease (one item, read by key). The drain
  lets go between two builds when it sees the marker, takes the lease back only
  after the update has had its turn, and an item-pages part ends early for the
  same reason and goes on in the next part. The update waits up to 25 seconds, the
  longest a call may take. A marker whose waiter is gone expires with the
  waiter's wait, so it delays nobody for long.

  Scenario: While a drain runs, an interactive single-page update completes
    Given a drain with four page builds queued
    When a single-page update arrives during the first build
    Then the update completes before the second build starts
    And the drain still builds all four pages

  Scenario: Nobody waits for ever behind a waiting task that has gone
    Given an interactive update that gave up waiting
    Then no waiting marker is left standing
