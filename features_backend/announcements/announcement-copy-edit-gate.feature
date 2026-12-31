Feature: Every announcement's words pass the site's copy edit before anything is sent
  The words of an X or LinkedIn announcement, each post of a thread included, go through the same Humanus copy edit a Story gets, with the site's own announcement policies. Words that break
  a rule, and words that could not be checked, are held and never handed to the channel. Nothing here posts to a real account.

  Scenario: Words that break a writing rule are held and nothing is sent
    Given an announcement whose words break one of the site's writing rules
    When the send step hands the announcement to the channel
    Then the channel received nothing
    And the hold says the copy edit found problems and names the rule

  Scenario: Every post of a thread is checked, so one bad reply holds the whole thread
    Given a thread whose second post breaks one of the site's writing rules
    When the send step hands the announcement to the channel
    Then the channel received nothing
    And the hold names the second post

  Scenario: A copy edit that cannot run holds the announcement
    Given an announcement and a copy edit that cannot run
    When the send step hands the announcement to the channel
    Then the channel received nothing
    And the hold says the words were not checked

  Scenario: Words that pass are handed to the channel
    Given an announcement whose words break no rule
    When the send step hands the announcement to the channel
    Then the channel received exactly that text

  Scenario: The copy edit runs when the send step is inside the procedure runner's event loop
    Given an announcement whose copy edit starts an event loop of its own
    When the send step hands the announcement to the channel inside a running event loop
    Then the channel received exactly that text

  Scenario: The site's check of announcement words answers without sending anything
    Given the site's announcement rules and words that break one of them
    When someone asks the site to check those words
    Then the answer lists the rule that was broken and says the words are not clean
    And the channel received nothing

  Scenario: A thread's link post is the Story's own title and is not copy-edited
    Given a thread whose link post is only the Story's title and the rules would flag that title
    When the send step hands the announcement to the channel
    Then the copy edit does not hold it
