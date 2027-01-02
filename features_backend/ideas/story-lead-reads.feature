@backend @context-lead-reads
Feature: Read today's story leads
  The router's daily story leads task finds story leads (conversation, acceptance, resurfaced, hub and cluster signals). Building them reads the whole publication, far past
  the hosted tools function's time and past the share of its own time the daily plan gives its signals, so the task runs in an invocation of its own, writes the leads once
  to the site's storage, and `ideas leads list` and `ideas leads show` read that one file, over MCP and on the command line. A day whose leads were not written is a failed
  run that people see, never a partial file. Reading calls no model and writes nothing. Nothing here touches production: the storage is in memory and records every call.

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
    Given a publication with one story lead and 300 pending References
    When the story leads task runs on two days
    Then the first run stores the file and the second writes nothing
    And the file names the pending References of the lead as context
    And no model is called and no idea is filed

  Scenario: The first file is written though the router may not list the bucket
    Given a publication with one story lead and 300 pending References
    And its storage answers 403 about a file that is not there
    When the story leads task runs
    Then the leads file is stored

  Scenario Outline: A day without a leads file is a failed run that people see
    Given a publication with one story lead and 300 pending References
    And <trouble>
    When the story leads task runs
    Then no leads file is stored
    And the router run on the Monitoring page says failed, and its error says "<words>"
    And one flag says the story leads were not written

    Examples:
      | trouble                                  | words                |
      | the time runs out before it is all read  | the time ran out     |
      | its storage bucket does not exist        | NoSuchBucket         |
      | its vector index does not exist          | index could not be found |

  Scenario: The flag closes when the leads are written again
    Given a publication with one story lead and 300 pending References
    And the time runs out before it is all read
    When the story leads task runs
    And the router has its time again and the task runs the next day
    Then the leads file is stored
    And no story leads flag is open

  Scenario Outline: The daily run starts the story leads task whatever the plan does
    Given a publication with one story lead and 300 pending References
    And <plan>
    When the router's daily run starts for the publication
    Then the story leads task is started once, in an invocation of its own

    Examples:
      | plan                                    |
      | nothing holds the plan back             |
      | the plan of an earlier run is still open |
      | the site is at its budget               |
