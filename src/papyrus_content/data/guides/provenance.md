# Identify who is editing a story

Set the editorial actor for your CLI session before writing a story. A person editing directly from an interactive terminal can run:

    export PAPYRUS_PROVENANCE='{"actorKind":"person"}'

For AI, supply the vendor, product, model name, model version and execution mode. Use the model identity provided by the runtime. For example, a tool acting with a person can use this shape, with its own actual values:

    export PAPYRUS_PROVENANCE='{"actorKind":"agent","executionMode":"interactive","agentVendor":"VENDOR","agentProduct":"PRODUCT","modelName":"MODEL","modelVersionStatus":"reported","modelVersion":"VERSION"}'

An unattended job sets executionMode to autonomous. If the provider withholds the version, set modelVersionStatus to unavailable and omit modelVersion. An agent editing at a person's request still declares actorKind agent. Declaration of provenance does not grant editorial permissions.

On MCP, send the same object as the provenance argument to papyrus_write. Papyrus records the authenticated account on the server and associates it with an interactive agent's edit. The tool accepts only the actor and model fields above.
