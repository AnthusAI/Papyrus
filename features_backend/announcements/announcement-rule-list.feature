Feature: A site announces by a list of rules, each with its own bar for the Story types it names
  The rules are an ordered list. Each rule names the Story types it announces, optionally the sections, and the star bar for them, so a site can announce Articles at 5 stars
  and Posts at 4. A Story is announced when any rule matches it, so where two rules are for the same Story the lower bar wins. Every rule carries the time it took effect, set by
  the server when the rule is added or its types, sections or bar change, and a Story is announced under a rule only if it was published, or reached the rule's bar, at or after
  that time: switching a rule on announces what comes next, never a backlog. The floors under every rule stay as they are (nothing under three stars, a five only from a person).
  These specs run the announce agent's decision over the real records. The rules take effect at 2026-11-13T09:00:00Z.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces by these rules, in Dry run:
      | types   | sections | min stars |
      | article |          | 5         |
      | post    |          | 4         |

  Scenario: An Article at 5 stars is announced
    When a 5-star Article is published
    Then the Story is announced on X
    And the Delivery records that it matched "Matched the rule for articles: 5 stars or more."

  Scenario: An Article at 4 stars is not announced, because its rule asks for 5
    When a 4-star Article is published
    Then nothing is announced on X
    And the reason is "below_bar"
    And the reason says "Its rating is below the bar of the rule for articles: 4 stars, and the bar is 5."

  Scenario: A Post at 4 stars is announced
    When a 4-star Post is published
    Then the Story is announced on X
    And the Delivery records that it matched "Matched the rule for posts: 4 stars or more."

  Scenario: A Post at 5 stars is announced under the Post rule too
    When a 5-star Post is published
    Then the Story is announced on X

  Scenario: A Post at 3 stars is not announced
    When a 3-star Post is published
    Then nothing is announced on X
    And the reason is "below_bar"
    And the reason says "Its rating is below the bar of the rule for posts: 3 stars, and the bar is 4."

  Scenario: Any 4-star rating counts for the Post rule, an agent's included
    When a Post that the machine "rating-agent" rated 4 stars is published
    Then the Story is announced on X

  Scenario: A five from an agent still never counts, because the floor still applies under every rule
    When a Post that the machine "rating-agent" rated 5 stars is published
    Then nothing is announced on X
    And the reason is "machine_five"
    When an Article that the machine "rating-agent" rated 5 stars is published
    Then nothing is announced on X
    And the reason is "machine_five"

  Scenario: A five from a person counts
    When an Article that the person "ellie" rated 5 stars is published
    Then the Story is announced on X

  Scenario: A Post published before the Post rule took effect is not announced
    When a 4-star Post went live at "2026-11-12T09:00:00Z" and was rated at "2026-11-12T10:00:00Z" and the announce agent looks at it
    Then nothing is announced on X
    And the reason is "before_rule"
    And the reason says "before the rule for posts took effect (13 Nov 2026 09:00 UTC)"

  Scenario: A Post published after the Post rule took effect is announced
    When a 4-star Post went live at "2026-11-13T09:00:00Z" and was rated at "2026-11-13T09:00:00Z" and the announce agent looks at it
    Then the Story is announced on X

  Scenario: An old Post that reaches the bar after the rule took effect is announced, because the rating is what triggers it
    When a 4-star Post went live at "2026-11-01T09:00:00Z" and was rated at "2026-11-14T09:00:00Z" and the announce agent looks at it
    Then the Story is announced on X

  Scenario: A Post rated before the rule that is published after it is announced, because publication is what triggers it
    When a 4-star Post went live at "2026-11-14T09:00:00Z" and was rated at "2026-11-01T09:00:00Z" and the announce agent looks at it
    Then the Story is announced on X

  Scenario: A Story with no record of when it went live is not guessed at
    When a 4-star Post went live at "" and was rated at "2026-11-14T09:00:00Z" and the announce agent looks at it
    Then nothing is announced on X
    And the reason is "time_unknown"

  Scenario: A type no rule names is not announced
    Given the site announces by these rules, in Dry run:
      | types   | sections | min stars |
      | article |          | 5         |
    When a 5-star Post is published
    Then nothing is announced on X
    And the reason is "type_not_announced"

  Scenario: A section limit belongs to its own rule
    Given the site announces by these rules, in Dry run:
      | types   | sections | min stars |
      | article |          | 5         |
      | article | security | 4         |
    When a 4-star Article in the "hardware" section went live at "2026-11-14T09:00:00Z" and was rated at "2026-11-14T09:00:00Z" and the announce agent looks at it
    Then nothing is announced on X
    And the reason is "below_bar"
    When a 4-star Article in the "security" section went live at "2026-11-14T09:00:00Z" and was rated at "2026-11-14T09:00:00Z" and the announce agent looks at it
    Then the Story is announced on X
    And the Delivery records that it matched "Matched the rule for articles in security: 4 stars or more."

  Scenario: Where two rules are for the same Story the lower bar wins
    Given the site announces by these rules, in Dry run:
      | types        | sections | min stars |
      | article      |          | 5         |
      | article,post |          | 4         |
    When a 4-star Article is published
    Then the Story is announced on X
    And the Delivery records that it matched "Matched the rule for articles and posts: 4 stars or more."

  Scenario: The Announcements list says which rule announced a Story
    When a 4-star Post is published
    Then the Announcements list says of the Delivery "Matched the rule for posts: 4 stars or more."

  Scenario: A rule that changes starts again, so what came before the change is not announced
    Given the owner lowers the Article bar to 4 stars at "2026-11-15T09:00:00Z"
    When a 4-star Article went live at "2026-11-14T09:00:00Z" and was rated at "2026-11-14T09:00:00Z" and the announce agent looks at it
    Then nothing is announced on X
    And the reason is "before_rule"
    When a 4-star Article went live at "2026-11-15T10:00:00Z" and was rated at "2026-11-15T10:00:00Z" and the announce agent looks at it
    Then the Story is announced on X
