Feature: People at a terminal add, change and remove the announcement rules
  `papyrus announcements settings show` lists the rules, numbered from 1. `settings set` adds a rule with `--add-rule types=post min-stars=4`, changes one with `--change-rule 2
  min-stars=4`, removes one with `--remove-rule 2`, and replaces the whole list from a file with `--rules-file`. Everything is checked and every refusal is a plain sentence. With
  `--dry-run` nothing is saved and the answer shows the rules as they would be. Only a person may change settings.

  Background:
    Given a site whose quality floor is 3 stars
    And the announcement commands run against the site's backend
    And the announcement settings are saved for the account "mom" in Dry run at 5 stars

  Scenario: Settings show lists the rules in order
    When a person types "papyrus announcements settings show"
    Then the announcement command succeeds
    And the announcement answer lists 1 rules
    And the announcement answer lists rule 1 for "article" with a bar of 5 stars

  Scenario: Adding the Post rule
    When a person types "papyrus announcements settings update --add-rule types=post min-stars=4"
    Then the announcement command succeeds
    And the settings list the rules:
      | types   | sections | min stars |
      | article |          | 5         |
      | post    |          | 4         |
    And the announcement answer lists rule 2 for "post" with a bar of 4 stars

  Scenario: A rule can name several types and sections as comma lists
    When a person types "papyrus announcements settings update --add-rule types=article,post sections=security,ai min-stars=3"
    Then the settings list the rules:
      | types        | sections    | min stars |
      | article      |             | 5         |
      | article,post | security,ai | 3         |

  Scenario: Two rules can be added at once
    When a person types "papyrus announcements settings update --add-rule types=post min-stars=4 --add-rule types=article sections=security min-stars=4"
    Then the settings list the rules:
      | types   | sections | min stars |
      | article |          | 5         |
      | post    |          | 4         |
      | article | security | 4         |

  Scenario: Changing a rule by its number keeps what is not named
    When a person types "papyrus announcements settings update --change-rule 1 min-stars=4"
    Then the settings list the rules:
      | types   | sections | min stars |
      | article |          | 4         |

  Scenario: Removing a rule by its number
    Given a person types "papyrus announcements settings update --add-rule types=post min-stars=4"
    When a person types "papyrus announcements settings update --remove-rule 1"
    Then the settings list the rules:
      | types | sections | min stars |
      | post  |          | 4         |

  Scenario: Changes use the numbers as they were, and apply as changes, removals, then additions
    Given a person types "papyrus announcements settings update --add-rule types=post min-stars=4"
    When a person types "papyrus announcements settings update --remove-rule 1 --change-rule 2 min-stars=5 --add-rule types=article min-stars=4"
    Then the settings list the rules:
      | types   | sections | min stars |
      | post    |          | 5         |
      | article |          | 4         |

  Scenario: A whole list can come from a file
    Given the rules file rules.json holds
      """
      [{"storyTypes": ["article"], "minStars": 5}, {"storyTypes": ["post"], "minStars": 4}]
      """
    When a person types "papyrus announcements settings update --rules-file {rules.json}" with the rules file rules.json
    Then the settings list the rules:
      | types   | sections | min stars |
      | article |          | 5         |
      | post    |          | 4         |

  Scenario: A rule number that is not a rule is refused
    When a person types "papyrus announcements settings update --remove-rule 3"
    Then the announcement command fails with "settings_refused"
    And the announcement answer says "There is no rule 3: the rules are numbered 1 to 1."

  Scenario: A rule the site would refuse is refused with its sentence and nothing is saved
    When a person types "papyrus announcements settings update --add-rule types=post min-stars=2"
    Then the announcement command fails with "settings_refused"
    And the announcement answer says "Rule 2 can't go below your quality floor of 3 stars."
    And the settings list the rules:
      | types   | sections | min stars |
      | article |          | 5         |

  Scenario: A rule with a word the command does not know is refused
    When a person types "papyrus announcements settings update --add-rule kind=post min-stars=4"
    Then the announcement command fails with "invalid_input"

  Scenario: A rule with no words is refused
    When a person types "papyrus announcements settings update --add-rule"
    Then the announcement command fails with "invalid_input"

  Scenario: A dry run shows the rules as they would be and saves nothing
    When a person types "papyrus announcements settings update --add-rule types=post min-stars=4 --dry-run"
    Then the announcement command succeeds
    And the dry run answer carries the same rules
    And the settings list the rules:
      | types   | sections | min stars |
      | article |          | 5         |

  Scenario: A dry run is refused with the same sentence a save would be
    When a person types "papyrus announcements settings update --add-rule types=post min-stars=2 --dry-run"
    Then the announcement command fails with "settings_refused"
    And the announcement answer says "Rule 2 can't go below your quality floor of 3 stars."

  Scenario: The check command shows the rules without saving
    When a person types "papyrus announcements settings check --add-rule types=post min-stars=4"
    Then the announcement command succeeds
    And the announcement answer lists 2 rules
    And the settings list the rules:
      | types   | sections | min stars |
      | article |          | 5         |

  Scenario: An agent may not change the rules
    When an AI agent types "papyrus announcements settings update --add-rule types=post min-stars=4"
    Then the announcement command fails with "blocked"
