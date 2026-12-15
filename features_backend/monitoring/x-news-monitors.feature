Feature: An X news monitor files X's news stories on its own schedule and within the site's X budget
  A site's X account can ask X's news endpoint what people are saying about its subjects. The monitor does it by Section, by searches the site writes, or from the
  account's personalized trends. Each mode has its own frequency and its own lookback window, every call is counted against the site's X read budget before it is made,
  and every story becomes one candidate Reference labelled as an X summary written by Grok.

  Scenario: Frequency and window default together and can be set apart
    Given an X news monitor with a weekly sections mode and a daily searches mode that looks back one week
    Then the sections mode looks back 168 hours
    And the searches mode runs every 1 day and looks back 168 hours

  Scenario: A window outside X's limits is refused in plain words
    When a site sets a lookback window of 721 hours
    Then the setting is refused saying the window must be between 1 and 720 hours

  Scenario: A tick before a mode is due makes no call and says when it is due
    Given an X news monitor with a weekly searches mode that last ran 2 days ago
    When the shared schedule ticks
    Then the searches mode is skipped with the words "skipped: not due until"
    And X was asked nothing

  Scenario: A manual run ignores the interval
    Given an X news monitor with a weekly searches mode that last ran 2 days ago
    When a person runs the monitor by hand
    Then X was asked for the searches mode's news

  Scenario: Thinner Sections ask X for more stories
    Given an X news monitor by Section with a busy Section holding 99 recent References and an empty Section holding none
    When the monitor runs by hand
    Then the busy Section asked X for 10 stories
    And the empty Section asked X for 100 stories
    And each Section's query is made of that Section's own terms

  Scenario: A call that would pass the site's X budget is not made
    Given an X news monitor with searches "first" and "second" and room in the budget for one call
    When the monitor runs by hand
    Then X was asked for "first" only
    And the run records that the next call would pass the site's X read budget and that no call was made over budget

  Scenario: A story is one candidate Reference labelled as an X summary
    Given X returns the same news story for two searches
    When the monitor runs by hand
    Then one candidate Reference is filed for the story
    And it is titled with the headline and addressed by the story's oldest post
    And it carries X's disclaimer and says the summary was written by Grok

  Scenario: X refusing personalized trends is reported with X's reason
    Given an X news monitor with a trends mode and X refuses personalized trends because the account lacks Premium
    When the monitor runs by hand
    Then the trends mode fails with X's reason
    And no news search replaces it
