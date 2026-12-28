# Tenancy: many publications on one stack

A backend is either a dedicated stack for one site or a shared stack for several tenants. Every tenant-owned record carries its tenant, a signed-in session acts for one tenant, and the isolation between tenants is tested by generated cases. A dedicated site's rows and calls are unchanged by any of this.

Documentation: [Multi-tenancy](../../docs/multi-tenancy.md), [Tenant key inventory](../../docs/tenant-key-inventory.md)

## A backend is dedicated or shared

This group covers the mode, the tenant on every record and the tables that record tenants.

- [A backend is deployed as a dedicated stack or as a shared stack](tenancy-mode.feature)
- [Every tenant-owned model carries an optional tenantId](tenant-field-everywhere.feature)
- [A shared stack records its tenants, their members and their hostnames](tenant-records.feature)
- [One backend serving several tenants](tenant-scoping.feature)

## A session and a function act for one tenant

The tenant comes from the token claims or the named tenant of an IAM caller, built once per call.

- [A signed-in session acts for one tenant, carried as role claims](tenant-session-claims.feature)
- [One tenant context for every function call](function-tenant-context.feature)

## Keys and listing

Every key that is the same for all tenants is made tenant-specific, and every table can list one tenant's rows.

- [One generated table says which keys are global and which tables can list a tenant](tenant-key-inventory.feature)
- [The knowledge models carry their tenant in every key](tenant-knowledge-keys.feature)
- [Every table can list one tenant's rows without reading the others](tenant-listing-index.feature)
- [Every reader of a language group strips the tenant prefix](language-group-tenant-prefix.feature)
- [Every automation carries its site's tenant](automation-tenant-id.feature)
- [A client that names no tenant cannot write a bare index key on a tenant's row](no-bare-index-key-on-a-tenant-row.feature)
- [Repair checklist steps and index keys of Stories that name a tenant](repair-rows-of-tenant-stories.feature)
- [The tenantId backfill reads every row when the store times out on a page](backfill-store-timeout.feature)

## Publishing as a tenant

Projections, pictures, the wiki and dry runs use the tenant's own scope and folder.

- [A projection can write under an output prefix](tenant-output-prefix.feature)
- [A projection lease for each tenant on a shared stack](tenant-fair-projection.feature)
- [Pictures saved on a tenant site can be published](tenant-story-images.feature)
- [A publish dry run reads a tenant's records in the tenant's own scope](publish-dry-run-tenant.feature)
- [The wiki is written into the publication's own tenant](knowledge-wiki-tenant.feature)

## Workers, the router and filing

Background work keeps the tenant of the publication it runs for.

- [A translation worker keeps the tenant of its own publication](localize-worker-tenant.feature)
- [A monitor delivers to a publication whose backend is stamped with a tenant](monitor-tenant-delivery.feature)
- [The router role may use every field a tenant client asks for](router-tenant-grants.feature)
- [A backend whose editorial records carry a tenant is written as that tenant](idea-tenant-scope.feature)

## Isolation is tested

- [Every way tenant A could reach tenant B is a generated case, and a gap fails the build](tenant-isolation-adversarial.feature)
