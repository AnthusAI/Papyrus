@backend @search @tenancy
Feature: A shared stack keeps one search document per tenant
  A shared stack serves several publications from one set of tables, and what keeps them apart is each row's tenant and the
  tenant-prefixed keys (docs/multi-tenancy.md). The search document is a derived copy of those rows, so it keeps the same boundary:
  one document per tenant under search/v1/<tenant>/, never one document filtered at read time, where a filter bug would show one
  publication another's unpublished Stories. The stream consumer writes each record to its own tenant's document (a Story by its row's
  tenantId, a Reference by the tenant its feed key names), the hosted tools read the document of the session's tenant, and a dedicated
  site keeps its one document at search/v1/ exactly, so no live site rebuilds. Everything here runs against an in-memory bucket and the
  real consumer, reader and commands, except the last scenario, which synthesises the shared staging backend.

  Scenario: Two tenants on one shared stack each search and see only their own Stories and References
    Given a shared stack whose stream has carried Stories and References of the tenants "alpha" and "beta"
    When an editor of "alpha" searches the Stories and the References for "school"
    Then they see only the Stories "alpha-story" and the References "alpha-ref"
    When an editor of "beta" searches the Stories and the References for "school"
    Then they see only the Stories "beta-story" and the References "beta-ref"
    And search is offered to an editor of either tenant

  Scenario: A stream record of one tenant never reaches another tenant's document
    Given a shared stack whose stream has carried Stories and References of the tenants "alpha" and "beta"
    When the stream carries a Story of "alpha", a Story with no tenant and a Reference whose feed key and tenant disagree
    Then the Story of "alpha" is in the document of "alpha" only
    And the record with no tenant and the ambiguous Reference are skipped and written to no document
    And nothing is written to a document that names no tenant

  Scenario: A session with no tenant claim reads no document
    Given a shared stack whose stream has carried Stories and References of the tenants "alpha" and "beta"
    When a session with no tenant claim asks for the search document
    Then it is refused before any document is read

  Scenario: A shared-stack rebuild without a tenant is refused
    Given a shared stack and an operator with AWS credentials who names no tenant
    When the operator runs papyrus system search-document rebuild --write
    Then the rebuild is refused, asking for --tenant, and nothing is read or written
    When the operator runs papyrus system search-document rebuild --tenant alpha --write
    Then only the document of "alpha" is rebuilt, from the corpora of "alpha"

  Scenario: A dedicated site keeps its one document at the same key
    Given a dedicated site with the fixed tenant "mom"
    When the stream carries a Story of "mom" and the rebuild marks the document built
    Then the Story's shard and the marker are written under search/v1/ with no tenant in the key
    And a rebuild naming the tenant "other" is refused and one naming "mom" is not

  Scenario: The shared stack has the Item stream, the consumer and the bucket after its first deploy
    Given the shared staging backend is synthesised after its first deploy
    Then the search document consumer reads the Item stream and knows the bucket and the tenancy mode "shared"
    And the word index's consumer hands Reference batches to the consumer by its deployed name
    And content-actions gains no search document setting and no post-deploy build
    And every function's environment is under the 3,500-byte budget
