Feature: The single announcement rule becomes a one-rule list without announcing anything new
  Before the list, a site's settings held one rules object: a bar, Story types, sections and "reviewed only". The release that made the rules a list moves each site's stored
  document once, in the deploy, and leaves a marker so later deploys read nothing else. The rule the old object becomes takes effect at the moment of the move, so no Story that is
  already published and rated is newly announceable: the ones that were announced are not announced again, and the ones that never were are not swept up. "Reviewed only" was
  never part of a rule's meaning, so it moves out beside the rules and stays one setting for the whole site. After the move every reader reads the list and nothing else.

  Background:
    Given a site whose quality floor is 3 stars
    And an X account "mom" is connected to the site
    And the announce agent may act without a person's release
    And the site announces Articles rated 5 stars, in Dry run

  Scenario: The one rules object becomes a one-rule list that takes effect at the move
    Given the site's stored settings are still the one rules object with a bar of 5 stars for Articles, reviewed only on
    When the deploy moves the announcement rules to the list at "2026-11-30T12:00:00Z"
    Then the migration says "moved"
    And the settings hold one rule for "article" with a bar of 5 stars that took effect at "2026-11-30T12:00:00Z"
    And reviewed Stories are required for the whole site
    And the settings no longer hold a rules object
    And the marker is kept under "_papyrus/migrations/announcement-rules.json"

  Scenario: An Article that was announced before the move is not announced again
    Given the announce agent already announced the Article before the move
    And the site's stored settings are still the one rules object with a bar of 5 stars for Articles, reviewed only off
    When the deploy moves the announcement rules to the list at "2026-11-30T12:00:00Z"
    And the announce agent looks at the Article it announced before the move
    Then the catalog still holds 1 Announcement

  Scenario: An Article that was published and rated before the move is not swept up by it
    Given a published 5-star Article that nobody announced went live at "2026-11-20T09:00:00Z" and was rated at "2026-11-20T09:30:00Z"
    And the site's stored settings are still the one rules object with a bar of 5 stars for Articles, reviewed only off
    When the deploy moves the announcement rules to the list at "2026-11-30T12:00:00Z"
    And the announce agent looks at the Article nobody announced
    Then nothing is announced on X
    And the reason is "before_rule"
    And the catalog holds no Announcement

  Scenario: What the old rule would announce from now on, the new rule announces
    Given the site's stored settings are still the one rules object with a bar of 5 stars for Articles, reviewed only off
    When the deploy moves the announcement rules to the list at "2026-11-13T08:00:00Z"
    And a 5-star Article is published
    Then the Story is announced on X

  Scenario: The next deploy reads only the marker
    Given the site's stored settings are still the one rules object with a bar of 5 stars for Articles, reviewed only off
    When the deploy moves the announcement rules to the list at "2026-11-30T12:00:00Z"
    And the deploy moves the announcement rules to the list again at "2026-12-01T12:00:00Z"
    Then the second run read only the marker and changed nothing
    And the settings hold one rule for "article" with a bar of 5 stars that took effect at "2026-11-30T12:00:00Z"

  Scenario: Until the move has run, the reader says so and does not read the old shape
    Given the site's stored settings are still the one rules object with a bar of 5 stars for Articles, reviewed only off
    When the settings are read before the deploy has moved them
    Then the reader refuses in words: "The announcement rules are being moved to the new list shape by this site's deploy. Try again when the deploy has finished."
