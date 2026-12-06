Feature: Hand a reply to the editor without using the X API
  Papyrus can prepare text but only an editor can decide whether to send it on X.

  Scenario: Reply to the selected post without switching to the root of the thread
    Given a local Opportunities search has captured a reply and its thread root
    When I select the captured reply and edit the draft
    Then I can copy the exact edited text
    And the composer opens for the exact reply with the edited text
    And no additional API request is made

  Scenario: Clipboard denial still lets an editor copy the draft manually
    Given a local Opportunities search has captured a reply and its thread root
    When I select the captured reply and edit the draft
    And permission to copy the reply is denied
    Then the reply text is selected for manual copy and the original post remains available
    And no additional API request is made

  Scenario: Save and reopen a ranked contribution without exporting a capture
    Given a local Opportunities search has captured a reply and its thread root
    When I run a ranked search from an accepted Reference and save the edited suggestion
    Then I can reopen that exact decision without another X search or an outbound request

  Scenario: Start discovery with recent editorially rated References
    Given a local Opportunities search has captured a reply and its thread root
    When I open the recent highly rated Reference shortlist
    Then it shows recent accepted References with higher ratings first without another X search
