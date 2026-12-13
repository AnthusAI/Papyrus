@backend @context-lead-reads
Feature: Read today's story leads
  The router's daily plan finds story leads (conversation, acceptance, resurfaced, hub and cluster signals). Building them reads the whole publication, far past the hosted
  tools function's time, so the plan writes them once to the site's storage and `ideas leads list` and `ideas leads show` read that one file, over MCP and on the command
  line. Reading calls no model and writes nothing. Nothing here touches production: the storage is in memory and records every call.

  Scenario: An agent with only the MCP connector reads the leads
    Given a publication whose signals find two leads
    When an editor's agent calls "ideas leads list" through the hosted papyrus tool
    Then it gets both leads with signal, anchor and accepted References
    And the answer says which plan produced them and when
    And each lead names the "ideas leads show" command that reads it and the answer hints at the first
    And no model is called and nothing is written

  Scenario: A pending Reference is shown as context only
    Given a lead that holds one pending Reference
    When the lead is shown
    Then that Reference is marked "not yet accepted"

  Scenario: No leads is a plain answer
    Given a publication whose signals find nothing
    When the leads are listed
    Then the answer says there are none and hints at curation

  Scenario: Another publication's leads are not readable
    Given a publication whose signals find two leads
    And another publication whose signals find one lead
    When an editor of the first publication asks for the other's lead
    Then nothing of it is returned
    And a caller who is not an editor reads nothing at all

  Scenario: An idea that already covers a lead's anchor is shown
    Given a publication whose signals find two leads and an idea covers the first
    When the leads are listed
    Then the first lead says an idea covers its anchor and the second says none does

  Scenario: The router writes the leads once and leaves an unchanged day alone
    Given a plan that found two leads
    When the plan writes its leads file twice
    Then the first write stores the file and the second writes nothing

  Scenario: A plan the time stopped writes no file
    Given a plan that found two leads
    When the plan writes its leads file with its signals cut short
    Then nothing is stored and the log line says why
