@backend @stories @translation
Feature: A Story told in several languages is one row in the Stories list
  Ryan, 2026-12-12: "Our localizations show on the board as completely separate stories, which is confusing. Now we have one ID for the story that includes the
  localizations, right? Could we use that to set up the board so that each story only exists one time on the board, even if it also has localizations?"

  A Story's translations share its language group, and the group is the original's lineage, so `papyrus stories list` (and the same tool over MCP) shows one row for each
  language group by default: the original, with a `translations` list that says each language's stage, status and last change. That is the picture the newsroom board
  shows, so an agent that only has the MCP connector sees what an editor sees. `--include-translations` lists every language version as a row of its own. Which row is
  the original is read from the rows (the group's own lineage), never from the shape of an id, and the translations of a page of Stories are read in batches of the
  language-group index, never one request for each Story.

  Scenario: A Story with two translations is one row
    Given a site with a Story in English with a Spanish translation that is published and a Chinese translation that is a draft
    When an editor lists the Stories through the papyrus tool
    Then the listed Stories are in the order "harbor, ferry"
    And the Story "harbor" lists the translations "es-419 published, zh-Hans draft"
    And the Story "ferry" lists no translations

  Scenario: The translations of a page are read in batches
    Given a site with 60 original Stories on one page and a translation of every other one
    When an editor lists the Stories 60 at a time through the papyrus tool
    Then the translations were read in 3 batched requests of the language-group index
    And no Story's translations were read on their own

  Scenario: A translation that is superseded or saved again shows its newest version only
    Given a site with a Story whose Spanish translation was saved twice and published at its second version
    When an editor lists the Stories through the papyrus tool
    Then the Story "harbor" lists the translations "es-419 published"

  Scenario: A translation never shortens a page
    Given a site with Stories "a, b" and a Spanish translation of each among them
    When an editor lists the Stories two at a time through the papyrus tool
    Then the first page holds "a, b" and the next page holds nothing

  Scenario: Every language version can still be listed
    Given a site with a Story in English with a Spanish translation that is published and a Chinese translation that is a draft
    When an editor lists the Stories with every language version through the papyrus tool
    Then the listed Stories are in the order "harbor, harbor--es-419, harbor--zh-Hans, ferry"
    And the Story "harbor" lists no translations
