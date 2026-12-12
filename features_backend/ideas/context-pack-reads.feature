@backend @context-pack-reads
Feature: Read today's context packs
  The router's daily plan finds context packs (conversation, acceptance, resurfaced, hub and cluster signals). Building them reads the whole publication, far past the hosted
  tools function's time, so the plan writes them once to the site's storage and `ideas packs list` and `ideas packs show` read that one file, over MCP and on the command
  line. Reading calls no model and writes nothing. Nothing here touches production: the storage is in memory and records every call.

  Scenario: An agent with only the MCP connector reads the packs
    Given a publication whose signals find two packs
    When an editor's agent calls "ideas packs list" through the hosted papyrus tool
    Then it gets both packs with signal, anchor and accepted References
    And the answer says which plan produced them and when
    And each pack names the "ideas packs show" command that reads it and the answer hints at the first
    And no model is called and nothing is written

  Scenario: A pending Reference is shown as context only
    Given a pack that holds one pending Reference
    When the pack is shown
    Then that Reference is marked "not yet accepted"

  Scenario: No packs is a plain answer
    Given a publication whose signals find nothing
    When the packs are listed
    Then the answer says there are none and hints at curation

  Scenario: Another publication's packs are not readable
    Given a publication whose signals find two packs
    And another publication whose signals find one pack
    When an editor of the first publication asks for the other's pack
    Then nothing of it is returned
    And a caller who is not an editor reads nothing at all

  Scenario: An idea that already covers a pack's anchor is shown
    Given a publication whose signals find two packs and an idea covers the first
    When the packs are listed
    Then the first pack says an idea covers its anchor and the second says none does

  Scenario: The router writes the packs once and leaves an unchanged day alone
    Given a plan that found two packs
    When the plan writes its packs file twice
    Then the first write stores the file and the second writes nothing

  Scenario: A plan the time stopped writes no file
    Given a plan that found two packs
    When the plan writes its packs file with its signals cut short
    Then nothing is stored and the log line says why
