Feature: The tenantId backfill reads every row even when the store times out on a page (PPY-aede4b)
  `papyrus content backfill-tenant-id` has no index to read: the tenantId index is sparse and holds only rows that already carry the tenant, so
  the rows to stamp are found by reading the whole table a page at a time. On a large table (Reference, ModelAttachment, ReferenceAttachment,
  SemanticRelation) AppSync now and then answers a page with `DynamoDB:ApiCallTimeoutException` ("Client execution did not complete before the
  specified timeout configuration: 10000 millis"), and the same page answers in under a second when it is asked again. The read sends that page
  again from the same page token, and, if it keeps timing out, asks for half as many rows from that token. It never skips a page and never
  reads one twice.

  Scenario: A page that times out once is read again and the table is read whole
    Given a table of 5 rows read 2 at a time whose page from row 2 times out once
    When the backfill reads every row of the table
    Then all 5 rows were read exactly once

  Scenario: A page that keeps timing out is read in smaller pages
    Given a table of 6 rows read 4 at a time whose pages of more than 2 rows always time out
    When the backfill reads every row of the table
    Then all 6 rows were read exactly once

  Scenario: A table that cannot be read at the smallest page is a failure, never a skipped page
    Given a table of 6 rows whose every page always times out
    When the backfill reads every row of the table
    Then the read failed with the store timeout and returned no partial list

  Scenario: The client treats the store timeout as a transient failure of a read
    When the client is sent a read answered with the store timeout once and then with rows
    Then the client returned the rows after one repeat
    When the client is sent a write answered with the store timeout
    Then the client sent the write once
