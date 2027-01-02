Feature: An editor can trace ratings without changing a published article's history
  Editors can look up a story's past ratings, including a cleared rating and the person who
  cleared it. Readers see changes to the published story; an editorial rating leaves their
  publication date and history intact.

  Scenario: Rating, clearing and retrying a Story through the editorial actions
    Given a published story receives rating changes through the newsroom and protected rating actions
    Then the private story history retains the old and new rating including the clearing editor
    When its publisher projects the detailed history and updated date on the article
    Then only original publication is visible and there is no updated date
    And private rating actors and values stay off the published page
