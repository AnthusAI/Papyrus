Feature: An editor deletes a Story that is not published, with a record of why
  An editor can delete a Story that is not published. The site records who deleted it and why before it removes anything, and a Story that changed since it was read is never deleted.

  Scenario: Delete refuses a published Story
    Given a Story in a site's records
    And the Story has a published page
    When the editor deletes it with a reason
    Then the delete is refused and says to unpublish first
    And nothing was written to the audit record or removed

  Scenario: Delete needs a reason
    Given a Story in a site's records
    When the editor deletes it with a blank reason
    Then the delete is refused for the missing reason

  Scenario: Delete records who and why before it removes anything
    Given a Story in a site's records
    When the audit record cannot be written
    Then the delete is refused and the Story is still there
    And when the record can be written the delete names the editor, the lane and the reason in it

  Scenario: Delete removes every version, text, relation, page and search entry
    Given a Story with versions, a step, a picture, attachments, relations and a translation request
    When the editor deletes it with a reason
    Then all of them are gone and the answer counts them
    And the search entry is removed

  Scenario: A stale revision deletes nothing
    Given a Story in a site's records
    When the Story changes after the editor read it and the editor deletes it
    Then the delete is refused as stale and the Story is still there
