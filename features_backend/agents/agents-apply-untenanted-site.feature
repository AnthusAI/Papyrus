Feature: An untenanted site's deploy applies its agent definitions as a tenanted site's does
  A site whose Amplify branch sets no PAPYRUS_TENANT_ID (Shipped, Pilobol.us) has no tenant, and its rows carry no `tenantId`. The Automation
  `tenantId` index is sparse, so it can never hold them. `papyrus agents apply` (and `agents schedules` and the Today page) read the site's
  automations through `list_tenant_rows`; for an untenanted client that is a bounded, named sweep of the small Automation table that keeps only
  the rows without a `tenantId`, so a site's build no longer stops with "needs a tenant". A tenanted site still reads through its index, and an
  untenanted read never sees another tenant's row.

  Background:
    Given an untenanted site backend

  Scenario: A new definition is applied on an untenanted site and the next deploy finds it
    When the build applies the definition "rate"
    Then the build reports "rate" as new
    When the build applies the definition "rate"
    Then the build reports "rate" as unchanged and sent no write

  Scenario: An automation the untenanted site already holds is found, not created again
    Given the site holds the automation "rate" written without a tenant
    When the build applies the definition "rate"
    Then the build changes "rate" once and creates no second automation

  Scenario: The untenanted listing reads the table in a named sweep and sees no tenant's row
    Given the site holds the automation "digest" written without a tenant
    And the site holds the automation "elsewhere" owned by the tenant "other-site"
    Then the tenant's automation listing holds "digest"
    And the site's automation listing does not hold "elsewhere"
    And the site's automations were read by the named whole-table list and never through the tenantId index
