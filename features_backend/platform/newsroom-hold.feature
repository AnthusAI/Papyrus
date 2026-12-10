Feature: A newsroom on hold refuses every write and keeps reading
  When a newsroom is moved to another account, an operator puts the old one on hold so that nothing can change between the final copy and the cutover.
  The hold is a deny statement in every table and bucket policy of the backend, so it stops the console, the command line, the functions, the monitors and
  the projection alike, on any release. Reading and the public pages keep working, the console says the newsroom is on hold and since when, and lifting
  the hold restores writing exactly as it was.

  Background:
    Given a newsroom backend with the Item, PublishedItem and Reference tables and a storage bucket

  Scenario Outline: Writes are refused while the hold is on
    Given an operator has put the newsroom on hold
    When someone tries to <call>
    Then the call is refused with a message saying the newsroom is on hold for a move
    And the message says reading works and saving is refused until the hold is lifted
    And no credential advice is added to the message
    And reading a Story and the public pages are unaffected

    Examples:
      | call               |
      | save a version     |
      | publish a Story    |
      | add a Reference    |
      | upload a picture   |

  Scenario: The hold leaves the policies the backend already had in place
    Given the backend already carries its own policy statements on a table and on the bucket
    When an operator puts the newsroom on hold
    Then every statement the backend already carried is still there, unchanged
    And each table and the bucket gained one hold statement

  Scenario: Putting the hold on again keeps the original start time
    Given an operator has put the newsroom on hold
    When an operator puts the newsroom on hold again later
    Then no policy was written
    And the hold still says it started at the first moment

  Scenario: A hold that reached only some tables is reported and can be finished
    Given a hold that reached the Item table and the bucket but not the Reference table
    When an operator asks for the hold status
    Then the status says the hold is partial and names the Reference table
    And putting the hold on finishes it with the original start time

  Scenario: The hold is visible in the console
    Given an operator has put the newsroom on hold
    When an editor opens the console
    Then the banner answer says the newsroom is held and since when it started

  Scenario: A newsroom that is not on hold shows no banner
    When an editor opens the console
    Then the banner answer says the newsroom is not held

  Scenario: Lifting the hold restores writing
    Given an operator has put the newsroom on hold
    When an operator lifts the hold
    Then saving a version works again
    And the policies the backend had before the hold are exactly as they were
    And a policy that held nothing else is gone

  Scenario: The hold is checked by the copy
    Given a source newsroom on hold with two Stories
    And an empty target newsroom
    When copy-backend runs twice
    Then each run says the source newsroom is held since the time the hold started
    And the second run plans no create, update or copy
    And a write attempted between the runs would have been refused

  Scenario: A copy of a source that is not on hold says writes may land after it
    Given a source newsroom that is not on hold
    When copy-backend reports on the source
    Then the report says the source is not held and writes may land after this copy

  Scenario: A monitor delivery during the hold is refused and delivered after the hold is lifted
    Given a monitor with one Story ready to deliver to a newsroom that is on hold
    When the router delivers while the hold is on
    Then the delivery is refused and kept for a later run
    And the router logs it as held, not as an error to fix
    When the hold is lifted and the router runs again
    Then the held Reference is delivered after the lift

  Scenario: A hold cannot start while a scheduled publish is pending
    Given the newsroom has two Stories scheduled to publish
    When an operator tries to put the newsroom on hold
    Then the hold is refused naming both scheduled publishes
    And nothing was changed on any table or bucket
