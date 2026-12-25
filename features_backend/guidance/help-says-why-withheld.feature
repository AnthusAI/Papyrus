Feature: Help says why a command is not offered here and what to run instead
  An agent connected only over MCP could not tell a command that does not exist from one that needs the command line: both were missing from help, and asking gave no reason. Now
  the help of a withheld command is its reference, the same words as everywhere, then why this connection does not offer it and the nearest command that it does. A group's help
  counts what it leaves out and names the line that lists it. The block is built from what the request already holds: help still reads nothing from the site.

  Background:
    Given a site whose hosted tools offer Story drafts and no Reference decisions

  Scenario Outline: A withheld command's help gives its reference, the reason and an alternative
    When an agent asks the hosted tools for help with "<command>"
    Then the help starts with the command's own reference
    And the help says "<reason>"
    And the reason has the code "<code>" and the alternative "<instead>"

    Examples:
      | command                          | code                | reason                                       | instead                          |
      | figures render                   | needs_local_machine | a browser on a person's machine              | papyrus figures check            |
      | stories save-revision-from-files | needs_local_machine | a browser on a person's machine              | papyrus stories save-revision    |
      | guidelines checks run            | command_line_only   | calls a model with the publication's own key | papyrus guidelines versions check |
      | images generate                  | feature_off         | background runner                            | none                             |
      | figures publish-design-system    | command_line_only   | runs on the Papyrus command line only        | none                             |
      | knowledge runs undo              | command_line_only   | AWS credentials                              | none                             |
      | references approve               | feature_off         | not switched on for this site                | none                             |

  Scenario: A system read is for the site's admins
    Given the site offers its system reads
    When an agent asks the hosted tools for help with "system costs show"
    Then the reason has the code "admin_only" and the alternative "none"

  Scenario: On a backend of several publications the reason is the backend
    Given the site is one of several publications on its backend
    When an agent asks the hosted tools for help with "knowledge proposals list"
    Then the reason has the code "tenant_backend" and the alternative "none"

  Scenario: A group's help counts what it leaves out, and lists it when asked
    When an agent asks the hosted tools for help with "figures"
    Then the help says "commands are not offered on this connection: papyrus figures --help --elsewhere"
    And the help does not name "figures render"
    When an agent asks the hosted tools for help with "figures --elsewhere"
    Then the list names every command of "figures" the tools do not offer, each with its reason, and none that they do

  Scenario: An offered command's help has no such block
    When an agent asks the hosted tools for help with "stories show"
    Then the help has no reason

  Scenario: The first help says where a newcomer starts
    When an agent asks the hosted tools for help with ""
    Then the help says "New here: papyrus guide getting-started"
    And the help says "Skills: papyrus skills list"

  Scenario: The reference is the same whoever asks, and every alternative is offered
    Then every withheld command's help begins with the command line's own reference, unchanged
    And every alternative named is a command the hosted tools offer
    And help asked nothing of the site

  Scenario: Running a withheld command is still refused
    When an agent sends the withheld command "figures render ./flow" to the hosted tools
    Then the run is refused as "unavailable"
