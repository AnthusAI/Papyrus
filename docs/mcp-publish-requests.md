# MCP publication requests

Specifications: [the mcp chapter](../features_backend/mcp/README.md) lists the features that prove what this page describes, in reading order.

`stories request-publish`, run on `papyrus_write`, publishes the current draft: the site's normal publish checks run first, and where the site's publish gate requires an approval, the signed-in session's own approval (a person's, or an agent's in an editor's session) satisfies it. The request identifies the exact version and content hash. A pending or rejected request is returned with its ID.

A request for a new version of a Story that is already published follows the same gate: the request names what would change (title, blurb, body, picture), and the editor's session approves it ([review requests](review-requests.md#the-publish-gate)).

The tool publishes the version it was asked about, in the same call, when the gate is off or the session's approval stands. A changed draft must be requested again. Tenant-scoped backends do not expose this operation because ReviewRequest records do not yet carry a tenant ownership key.
