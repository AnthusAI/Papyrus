# MCP publication requests

Specifications: [the mcp chapter](../features_backend/mcp/README.md) lists the features that prove what this page describes, in reading order.

`stories request-publish`, run on `papyrus_write`, asks for a person's approval of the current draft when the site's publish gate requires it. The request identifies the exact version and content hash, and the site's normal publish checks run first. A pending or rejected request is returned with its ID. An agent's approval never satisfies a gate that requires a person.

An agent's request for a new version of a Story that is already published always waits for a person, on every site: the request names what would change (title, blurb, body, picture), and a person approving it in the Notification Center publishes that version ([review requests](review-requests.md#the-publish-gate)).

The tool does not publish. When the gate is off or a person has approved the version, it directs the caller to the staff console. A changed draft must be requested again. Tenant-scoped backends do not expose this operation because ReviewRequest records do not yet carry a tenant ownership key.

## Conditional publication, defined (not offered)

Publishing stays with a person. The tool remains the exact-version approval request above until the conditions below are proven in production; nothing here adds a publish tool. A conditional publish, when it is built, is the same request with a final step the person's approval authorizes, and it holds only if every one of these is true at the moment it commits:

- **The approval is the person's, for this version.** An approved `ReviewRequest` names the Story lineage, the exact version id and the content hash the request returned, and was answered by a person (never an agent). A changed draft has a new hash and needs a new request.
- **The gate is checked again, not remembered.** The site's publish validation and editorial check run at commit time, against the same version; an approval never carries over a check that now fails.
- **One transaction ties them together.** The Story version's conditional update (current, same lineage, same revision and hash, the backend's tenant) and a condition check on the approved request commit together, as the Story draft save does, so a draft saved or a request revoked in between fails the publish as stale.
- **Only the existing gates decide.** A site that requires a person's approval still does; a site with the gate off needs no approval, exactly as in the console. The tool never widens what the gate allows.
- **Tenant-scoped backends need an ownership key first.** Until `ReviewRequest` carries a tenant, the request tool is not offered on a tenant-scoped backend, and neither would a conditional publish be.

Until then `stories request-publish` returns the staff-console handoff and never publishes.
