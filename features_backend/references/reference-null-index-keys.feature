@backend @reference-null-index-keys
Feature: A Reference never stores a NULL for an index key attribute
  Some Reference attributes are the partition or sort key of a secondary index. DynamoDB gives such an attribute one type, and a NULL is a different type from
  a string: a row that stores a NULL there cannot be updated again ("attempted to update the secondary index key to unsupported type"). Before the topic index
  made the source date a key, a Reference created with no source date stored a NULL for it, and those rows could no longer be given their other keys. An
  attribute that has no value is therefore absent, never null. Nothing here touches production: the backend is in memory.

  Scenario: A Reference created with no source date has no sourcePublishedAt attribute
    Given a source with no publication date
    When it is registered as a Reference and created through the backend client
    Then the create request names no sourcePublishedAt
    And the create request names no index key attribute with a null value

  Scenario: The backfill removes a stored NULL source date and then sets the row's other keys
    Given an accepted Reference whose source date is stored as a NULL and that has no feed keys
    When the feed key backfill runs
    Then the source date attribute is gone from the row
    And the row has its feed keys
    And the run counts one null key removed

  Scenario: A second run writes nothing
    Given an accepted Reference whose source date is stored as a NULL and that has no feed keys
    When the feed key backfill runs
    And the feed key backfill runs again
    Then the second run wrote nothing and removed no null key

  Scenario: A dry run reports the NULL keys and writes nothing
    Given an accepted Reference whose source date is stored as a NULL and that has no feed keys
    When the feed key backfill runs as a dry run
    Then the dry run counts one null key removed
    And the dry run wrote nothing and left the NULL stored
