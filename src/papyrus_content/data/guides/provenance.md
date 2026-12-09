# Identify your Papyrus session

CLI commands use the declaration in `PAPYRUS_PROVENANCE` throughout a shell session. A person using an interactive terminal can declare their own work.

    export PAPYRUS_PROVENANCE='{"actorKind":"person"}'

An agent supplies its actual vendor, product and model, including when a person directed its work. Replace the example strings with what your host reports.

    export PAPYRUS_PROVENANCE='{"actorKind":"agent","executionMode":"interactive","agentVendor":"Example vendor","agentProduct":"Example assistant","modelName":"Example model","modelVersionStatus":"unavailable"}'

Choose `interactive` when working on behalf of a person, or `autonomous` when the agent initiated the work. For a known version, use `"modelVersionStatus":"reported"` and include the exact `modelVersion`. If the provider withholds its version, use `unavailable` and omit `modelVersion`.

Configure an MCP HTTP connection once by setting `X-Papyrus-Provenance` to the same JSON object. Hosts that accept only tool parameters can send the object as `provenance` on each `papyrus`, `papyrus_write` or reader tool call. A per-call declaration takes precedence when you change models. A hosted staff MCP connection acts as an agent. A person acting directly can use the CLI or Newsroom.

Use `papyrus guide provenance` or `papyrus help` before configuring a session. Reads require identification and create no editorial history. The server uses the authenticated account for permissions and records its identity separately when a story changes.
