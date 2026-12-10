Feature: The monitors run twice a day, at 3 AM and 3 PM Eastern
  The monitors cost money on every pass (paid web searches, item enrichment, Cyclotron decisions), and until
  December 2026 their schedules woke them every few minutes or every hour all day. Ryan's decision (2026-12-10):
  the monitors run twice a day, at 3:00 AM and 3:00 PM in New York. Every schedule that starts monitoring work
  fires only inside those two hours, at its own minute, in the America/New_York time zone, so daylight saving
  moves the UTC instant and never the clock time.

  Inside each window the collectors run first, at 3:00. The web-search collector shares one 80 second read
  budget among its seven monitors, so it wakes every five minutes through the hour and a pass stopped by the
  budget resumes on the next wake rather than twelve hours later. Each router pass follows at its own minute
  in the same hour. The two daily monitor-stories passes run once, at 3:30 AM. A monitor's stored cadence still
  gates its collector: a daily monitor (ttab, huggingface, the web monitors with their `runAt` time) runs in one
  window a day and skips the other.

  Three schedules on the same switch are not monitors but drains of work people start, and keep their
  five-minute rate so nobody waits half a day: the editors' research assignments, emailed References
  and the prediction requests for References created on a site. The decision collector (the 2-minute
  collect, the held monitors' 15-minute collect and the decision-ready doorbell) only finishes work
  already posted and keeps its own switch and rates; the operator alert listener keeps its own schedules too.

  Background:
    Given the monitoring stack template with its parameters

  Scenario: Every monitor schedule fires only in the 3 AM and 3 PM hours, New York time
    Then every monitor schedule on the ScheduleState switch is in the America/New_York time zone
    And every monitor schedule on the ScheduleState switch fires only in the 3 AM and 3 PM hours

  Scenario: The drains of work people start keep their five-minute rate
    Then the research assignments, email references and reference predictions schedules run every 5 minutes on the ScheduleState switch

  Scenario: The collectors start each window at 3:00
    Then the collect schedules of hn, ttab, huggingface, papers-arxiv-ai, papers-arxiv-security, papers-huggingface and feed-metr fire at 3:00 AM and 3:00 PM
    And the web-search collect schedule wakes every five minutes from 3:00 to 3:55, AM and PM

  Scenario: The routers run after the collectors in the same hour
    Then every route schedule fires after minute 0 of the 3 AM and 3 PM hours

  Scenario: Monitor stories are drafted once a day
    Then both monitor-stories schedules fire once a day, at 3:30 AM New York time

  Scenario: The decision collector and the operator listener keep their own rates
    Then the 2-minute collect schedule, the held monitors' collect schedule and the operator schedules have no time zone and keep their rates
