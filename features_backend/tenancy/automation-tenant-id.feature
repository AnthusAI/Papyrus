Feature: Every automation carries its site's tenant, and rows written without one are stamped once
  The site lists its automations through the Automation `tenantId` index: `papyrus procedures apply-definitions` and `agents schedules` read it to find each
  agent's automation, and the Today page reads it to show them. The index is sparse, so it holds only rows that carry a `tenantId`. A write by a
  client that has the site's tenant always stamps it, on a create and on an update, with no setting a deploy must turn on first. The writes made
  before that (on Machines on Machines the `rate` and `story-localize` automations, and in fact every row of the other tenant-owned models) carry
  none, so the index lists nothing and `agents apply` called `rate` missing. `papyrus content backfill-tenant-id --tenant ID` stamps those rows
  once: a dry run unless `--apply`, it changes the tenant and nothing else (each write sends the row's own `updatedAt` and its composite key partners back), never touches a row that names another tenant, and a second run writes
  nothing. Until the backfill has run, `agents apply` refuses an agent whose automation exists without a tenant, naming the command, instead of
  failing the deploy on a create of a row that is already there.

  Background:
    Given a site backend whose tenant is "machines-on-machines"

  Scenario: An automation created by an operator carries the site's tenant and is listed by the tenant index
    When an operator creates the automation "digest"
    Then the stored automation "digest" carries the tenant "machines-on-machines"
    And the tenant's automation listing holds "digest"

  Scenario: A new agent's automation created by the deploy is found by the next deploy
    When the build applies the definition "rate"
    Then the stored automation "rate" carries the tenant "machines-on-machines"
    And the build reports "rate" as new
    When the build applies the definition "rate"
    Then the build reports "rate" as unchanged and sent no write

  Scenario: An operator who acts for no tenant cannot create a row the site's next deploy would stop on
    Given the site holds the automation "digest" owned by the tenant "machines-on-machines"
    When an operator who acts for no tenant creates the automation "hygiene"
    Then the create is refused naming "machines-on-machines" and "PAPYRUS_TENANT_ID"
    And no write was sent

  Scenario: Updating an automation that was written without a tenant stamps it
    Given the site holds the automation "digest" written without a tenant
    When an operator switches off the automation "digest"
    Then the stored automation "digest" carries the tenant "machines-on-machines"
    And the tenant's automation listing holds "digest"

  Scenario: The deploy refuses an agent whose automation exists without a tenant
    Given the site holds the automation "rate" written without a tenant
    When the build applies the definition "rate"
    Then the build is refused naming "rate" and "content backfill-tenant-id"
    And no write was sent

  Scenario: The deploy of a site with no tenant refuses an agent whose automation carries one, and does not send the operator to the backfill
    Given an untenanted site backend
    And the site holds the automation "rate" owned by the tenant "anth-us"
    When the build applies the definition "rate"
    Then the build is refused naming "rate" and "clear-tenant-id"
    And the build's refusal does not name "backfill-tenant-id"
    And no write was sent

  Scenario: The backfill dry run reports what it would stamp and writes nothing
    Given the site holds the automation "rate" written without a tenant
    And the site holds the message "m-1" written without a tenant
    When the backfill runs for the tenant "machines-on-machines" as a dry run
    Then the backfill would stamp 1 Automation row and 1 Message row
    And no write was sent

  Scenario: The backfill stamps rows without a tenant and leaves other tenants' rows alone
    Given the site holds the automation "rate" written without a tenant
    And the site holds the automation "story-localize" written without a tenant
    And the site holds the automation "elsewhere" owned by the tenant "other-site"
    And the site holds the automation "digest" owned by the tenant "machines-on-machines"
    When the backfill runs for the tenant "machines-on-machines" with --apply
    Then the stored automation "rate" carries the tenant "machines-on-machines"
    And the stored automation "story-localize" carries the tenant "machines-on-machines"
    And the stored automation "elsewhere" carries the tenant "other-site"
    And the backfill wrote 2 rows and left 1 row of another tenant
    And each stamped row's other fields are as they were
    When the backfill runs for the tenant "machines-on-machines" with --apply
    Then no write was sent

  Scenario: The backfill changes the tenant and nothing else, not even the row's last-updated time
    The site's update resolver gives a write the time of the write unless the write names updatedAt, so the backfill sends each row's own
    updatedAt back. Lists sorted by updatedAt keep their order, and nothing looks freshly edited because it was stamped.
    Given the site holds the automation "rate" written without a tenant and last updated at "2026-11-01T09:00:00.000Z"
    When the backfill runs for the tenant "machines-on-machines" with --apply
    Then the Automation row "rate" now names the tenant "machines-on-machines" and still says it was last updated at "2026-11-01T09:00:00.000Z"
    And each stamped row's other fields are as they were

  Scenario: A row whose updatedAt is part of a composite index key is stamped with the whole key
    The resolver refuses a write that names one field of any composite index sort key without the others. Assignment sorts by status and
    updatedAt, by status and createdAt, and by priority and createdAt, so a stamp that keeps updatedAt sends status, createdAt and priority
    back as well (the second Distinctive stamp, on 6.7.2, failed on status#createdAt).
    Given the site holds the assignment "a-1" written without a tenant, status "open", last updated at "2026-10-21T01:10:55.647Z"
    When the backfill runs for the tenant "machines-on-machines" with --apply
    Then the site refused no write
    And the Assignment row "a-1" now names the tenant "machines-on-machines" and still says it was last updated at "2026-10-21T01:10:55.647Z"
    And the stored assignment "a-1" still has the status "open"
    And each stamped row's other fields are as they were

  Scenario: A row whose composite key partner is empty is listed, not written
    A stamp of such a row would either be refused or write a broken index key, so it is left and named in the report.
    Given the site holds the assignment "a-2" written without a tenant, status "open", with no priority
    When the backfill runs for the tenant "machines-on-machines" with --apply
    Then no write was sent
    And the report lists the Assignment row "a-2" as unwritable for want of "priority"

  Scenario: A procedure run, whose model once left updatedAt implicit, keeps its time too
    Only a declared updatedAt is in a model's update input. Every model the stamp writes declares it now, so no stamp moves a row's time.
    Given the site holds the procedure run "run-1" written without a tenant and last updated at "2026-11-01T09:00:00.000Z"
    When the backfill runs for the tenant "machines-on-machines" with --apply
    Then the site refused no write
    And the ProcedureRun row "run-1" now names the tenant "machines-on-machines" and still says it was last updated at "2026-11-01T09:00:00.000Z"

  Scenario: After the backfill the deploy finds the agent's automation and creates nothing
    Given the site holds the automation "rate" written without a tenant
    When the backfill runs for the tenant "machines-on-machines" with --apply
    And the build applies the definition "rate"
    Then the build changes "rate" once and creates no second automation
    When the build applies the definition "rate"
    Then the build reports "rate" as unchanged and sent no write

  Scenario: The backfill needs a tenant named on the command line and no tenant in the environment
    When the backfill runs with no tenant
    Then the backfill is refused because it requires a tenant
    When the backfill runs with a tenant set in the environment
    Then the backfill is refused because it reads every row

  Scenario: Every request the automation writes and the backfill send is accepted by the site's GraphQL schema
    Given the site holds the automation "rate" written without a tenant
    When an operator creates the automation "digest"
    And an operator switches off the automation "digest"
    And the backfill runs for the tenant "machines-on-machines" with --apply
    Then the tenant's automation listing holds "rate"
    And every request sent is accepted by the GraphQL schema Amplify generates from the data schema
    And the requests include a create, an update and the tenant listing of Automation
