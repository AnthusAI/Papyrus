Feature: A site moves its published Stories in some sections to a new Story type, in place, without moving a page
  A site that adds a Story type has published Stories that are that type in all but name (Shipped's signals become Releases). Republishing each
  one would run it through the publish gates again for a change to one field. The type migration changes the stored type of the Stories published
  in the sections it is given, in place: the current version, its draft and every published row. It reads only indexes, plans before it writes,
  and refuses a plan in which any page would move under the site's configuration. Superseded versions keep the type they had, and running it
  again changes nothing. The same command with the two types swapped undoes it.

  Background:
    Given a site whose sections "open-weights" and "stories" are declared, and whose Story types are "release, article"
    And two articles published in "open-weights", one with a draft, and one article published in "stories"

  Scenario: The plan counts the Stories and rows of the sections it names, and writes nothing
    When the type migration from "article" to "release" in "open-weights" is planned against the site's configuration
    Then the plan changes 2 Stories in "open-weights": 3 Item rows and 2 published rows
    And the Story in "stories" is not in the plan
    And the superseded versions are kept as history
    And no page moves, so the plan is not blocked

  Scenario: Applying the plan changes the type in place and keeps the update times
    When the type migration from "article" to "release" in "open-weights" is planned against the site's configuration
    And the type plan is applied
    Then the 5 rows of the 2 Stories are of type "release" with the matching type and status key
    And each row keeps its update time
    And applying the type plan again updates nothing

  Scenario: A type the site does not offer is refused
    When the type migration from "article" to "rumour" in "open-weights" is planned against the site's configuration
    Then the plan has the problem that "rumour" is not one of the site's Story types
    And applying the type plan is refused

  Scenario: A plan that would take the Stories out of the listings is blocked
    When the type migration from "article" to "release" in "open-weights" is planned against a configuration that does not list releases
    Then the type plan is blocked and applying it is refused

  Scenario: A plan whose pages would move is blocked
    When the type migration from "article" to "release" in "open-weights" is planned against a configuration that gives releases their own base and no "open-weights" section
    Then the type plan is blocked and applying it is refused

  Scenario: A plan not checked against a configuration is never applied
    When the type migration from "article" to "release" in "open-weights" is planned with no configuration
    Then applying the type plan is refused
