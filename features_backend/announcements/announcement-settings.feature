Feature: The site owner decides what is announced
  Announcing is the most public thing a site does, so it is off until the owner turns it on, and the owner sets
  the rules, the budget and the pause. The rules are a list: each rule names the Story types it announces and the star bar for them,
  so a site can announce Articles at 5 stars and Posts at 4. A Story is announced when any rule matches. Every rule is enforced where
  the settings are saved, not only on the page. (Which Stories a rule announces is in announcement-rule-list.feature.)

  Background:
    Given a site "mom" with a fake X and encrypted parameter storage
    And an admin named "ryan" and an editor named "ellie"

  Scenario: Everything is off until the owner turns it on
    When ellie reads the announcement settings
    Then the mode is "off"
    And no announcement rules are set
    And the budget is not set
    And announcements are not paused

  Scenario: A rule cannot go below the site's quality floor
    When ryan saves the announcement settings with a minimum of 2 stars
    Then the announcement request is refused with "Rule 1 can't go below your quality floor of 3 stars."

  Scenario: Dry run needs a rule to announce by
    Given ryan connected the X account "mom_test"
    When ryan saves the announcement settings with the mode "dry_run"
    Then the announcement request is refused with "Add at least one rule before choosing Dry run or On."

  Scenario: Dry run needs a connected account
    Given ryan saves the announcement settings with a minimum of 5 stars
    When ryan saves the announcement settings with the mode "dry_run"
    Then the announcement request is refused with "Connect an X account before choosing Dry run or On."

  Scenario: Dry run is allowed once the account is connected
    Given ryan saves the announcement settings with a minimum of 5 stars
    And ryan connected the X account "mom_test"
    When ryan saves the announcement settings with the mode "dry_run"
    Then the mode is "dry_run"

  Scenario: On also needs the label confirmation and a budget
    Given ryan saves the announcement settings with a minimum of 5 stars
    And ryan connected the X account "mom_test"
    When ryan saves the announcement settings with the mode "on"
    Then the announcement request is refused with "Confirm that the account shows X's Automated label before turning announcements on."
    When ryan confirms the Automated label and saves the mode "on"
    Then the announcement request is refused with "Enter a budget per X billing cycle before turning announcements on."
    When ryan confirms the Automated label, sets the budget to 10 and saves the mode "on"
    Then the mode is "on"
    And the budget is 10

  Scenario: Only Articles and Posts can be announced, never References
    When ryan saves the announcement settings with the story types "reference"
    Then the announcement request is refused with "Rule 1 names 'reference', which is not a Story type that is announced. Choose Articles or Posts; References are never announced."

  Scenario: A rule must name at least one Story type
    When ryan saves a rule with no Story types
    Then the announcement request is refused with "Rule 1 has no Story types. Choose Articles, Posts or both."

  Scenario: A rule's bar is a whole number of stars from 3 to 5
    When ryan saves the announcement settings with a minimum of 6 stars
    Then the announcement request is refused with "Star ratings stop at 5 (rule 1)."
    When ryan saves a rule with the bar "four"
    Then the announcement request is refused with "Rule 1 needs a minimum star rating from 3 to 5."

  Scenario: Rules are a list, never a single object
    When ryan saves rules that are one object
    Then the announcement request is refused with "Rules are a list: each rule has Story types and a star minimum."

  Scenario: Reviewed only is a setting for the whole site, not for one rule
    When ryan saves a rule that carries reviewed only
    Then the announcement request is refused with "Rule 1 has reviewed only. That is one setting for the whole site, not a rule."

  Scenario: Limiting to sections and raising the bar are saved
    When ryan saves the announcement settings with a minimum of 4 stars in the sections "Security"
    Then the minimum rating is 4 stars
    And the sections are "Security"

  Scenario: A site can have a different bar for each Story type
    When ryan saves these announcement rules:
      | types   | sections | min stars |
      | article |          | 5         |
      | post    |          | 4         |
    Then the announcement rules are:
      | rule | types   | sections | min stars |
      | 1    | article |          | 5         |
      | 2    | post    |          | 4         |

  Scenario: The same rule twice is refused, naming both
    When ryan saves these announcement rules:
      | types   | sections | min stars |
      | article |          | 5         |
      | article |          | 5         |
    Then the announcement request is refused with "Rule 2 repeats rule 1."

  Scenario: Two rules for the same type are allowed, and the lower bar is the one that matters
    When ryan saves these announcement rules:
      | types   | sections | min stars |
      | article |          | 5         |
      | article | Security | 4         |
    Then the announcement rules are:
      | rule | types   | sections | min stars |
      | 1    | article |          | 5         |
      | 2    | article | Security | 4         |

  Scenario: The server sets the time a rule took effect, and a client cannot choose it
    Given the clock reads "2026-12-01T09:00:00Z" on the site
    When ryan saves a rule for posts at 4 stars that claims it took effect "2020-01-01T00:00:00Z"
    Then rule 1 took effect at "2026-12-01T09:00:00Z"

  Scenario: A rule that is left alone keeps the time it took effect, and a rule that changes starts again
    Given the clock reads "2026-12-01T09:00:00Z" on the site
    And ryan saves these announcement rules:
      | types   | sections | min stars |
      | article |          | 5         |
    When the clock reads "2026-12-05T10:00:00Z" on the site
    And ryan saves these announcement rules:
      | types   | sections | min stars |
      | article |          | 5         |
      | post    |          | 4         |
    Then rule 1 took effect at "2026-12-01T09:00:00Z"
    And rule 2 took effect at "2026-12-05T10:00:00Z"
    When the clock reads "2026-12-09T11:00:00Z" on the site
    And ryan saves these announcement rules:
      | types   | sections | min stars |
      | post    |          | 4         |
      | article |          | 4         |
    Then the rule for "post" took effect at "2026-12-05T10:00:00Z"
    And the rule for "article" took effect at "2026-12-09T11:00:00Z"

  Scenario: Reviewed Stories are not required until the owner turns it on
    When ellie reads the announcement settings
    Then reviewed Stories are not required

  # What counts as a person having reviewed a Story is defined in announcement-human-review-stamp.feature and story-review-stamp.feature.
  Scenario: The owner can require that a person reviewed a Story before it is announced
    When ryan saves the announcement settings requiring reviewed Stories
    Then reviewed Stories are required
    When ryan saves the announcement settings with a minimum of 4 stars
    Then reviewed Stories are required
    And reviewed Stories are required for every rule alike

  Scenario: Reviewed Stories required is on or off and nothing else
    When ryan saves the announcement settings with reviewed Stories required set to "sometimes"
    Then the announcement request is refused with "Reviewed only is on or off."

  Scenario: Post spacing is empty until the owner sets it, and empty means no spacing
    When ellie reads the announcement settings
    Then no account has post spacing

  Scenario: The owner can set post spacing for one account
    When ryan saves post spacing of 30 minutes for "x#handle"
    Then the post spacing of "x#handle" is 30 minutes
    And the announcement settings the pipeline reads show the post spacing of "x#handle" as 30 minutes

  Scenario: Post spacing is a whole number of minutes for a named account
    When ryan saves post spacing of 0 minutes for "x#handle"
    Then the announcement request is refused with "Post spacing for x#handle is a whole number of minutes, 1 or more; leave the account out for no spacing."
    When ryan saves post spacing of 30 minutes for "handle"
    Then the announcement request is refused with "Name the account as <channel>#<account>, such as x#handle; not 'handle'."

  Scenario: An editor cannot set post spacing
    When ellie tries to save post spacing of 30 minutes for "x#handle"
    Then the announcement request is refused with "Your role cannot do this."

  Scenario: The prices are editable and carry the date they were copied
    When ryan saves the price of a post with a link as 0.25 as of "2026-12-01"
    Then the price of a post with a link is 0.25 as of "2026-12-01"

  Scenario: Pausing stops everything and shows who and why
    When ryan pauses announcements
    Then announcements are paused with the reason "manual"
    And the pause names "ryan"
    When ryan resumes announcements
    Then announcements are not paused

  Scenario: Resuming keeps who paused and who resumed, so the settings can still answer
    When ryan pauses announcements because "Checking the X drafts"
    Then announcements are paused with the reason "manual"
    And the pause says "Checking the X drafts"
    When ryan resumes announcements because "Drafts look right"
    Then announcements are not paused
    And the settings keep the last pause by "ryan" for "Checking the X drafts"
    And the settings keep the last resume by "ryan" saying "Drafts look right"
    When ryan pauses announcements
    Then the pause names "ryan"
    And the settings still keep the last resume by "ryan" saying "Drafts look right"

  Scenario: Resuming announcements that are not paused changes nothing
    When ryan resumes announcements
    Then announcements are not paused
    And the settings keep no last resume

  Scenario: An editor can read the settings but not change them
    When ellie tries to save the announcement settings with the mode "off"
    Then the announcement request is refused with "Your role cannot do this."
