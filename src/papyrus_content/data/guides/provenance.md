# Identify your Papyrus session

CLI commands use the declaration in `PAPYRUS_PROVENANCE` throughout a shell session. A person using an interactive terminal can declare their own work.

    export PAPYRUS_PROVENANCE='{"actorKind":"person"}'

An agent supplies its actual vendor, product and model, including when a person directed its work. Replace the example strings with what your host reports.

    export PAPYRUS_PROVENANCE='{"actorKind":"agent","executionMode":"interactive","agentVendor":"Example vendor","agentProduct":"Example assistant","modelName":"Example model","modelVersionStatus":"unavailable"}'

Choose `interactive` when working on behalf of a person, or `autonomous` when the agent initiated the work. For a known version, use `"modelVersionStatus":"reported"` and include the exact `modelVersion`. If the provider withholds its version, use `unavailable` and omit `modelVersion`.

Configure an MCP HTTP connection once by setting `X-Papyrus-Provenance` to the same JSON object. Hosts that accept only tool parameters can send the object as `provenance` on each `papyrus`, `papyrus_write` or reader tool call. A per-call declaration takes precedence when you change models. A hosted staff MCP connection acts as an agent. A person acting directly can use the CLI or Newsroom.

## Headers for each MCP client

The header value is the same one-line JSON object as above, with all six agent fields: `actorKind`, `executionMode`, `agentVendor`, `agentProduct`, `modelName` and `modelVersionStatus`. A header without `modelName` or `modelVersionStatus` is refused with `invalid_provenance` on every call. Replace the example strings with what your host reports. The sites' server addresses are in `docs/mcp-connect.md`.

Google Antigravity, in `~/.gemini/config/mcp_config.json`:

    {
      "mcpServers": {
        "papyrus-shipped": {
          "serverUrl": "https://newsroom.shipped.anth.us/api/mcp",
          "headers": {
            "X-Papyrus-Provenance": "{\"actorKind\":\"agent\",\"executionMode\":\"interactive\",\"agentVendor\":\"Google\",\"agentProduct\":\"Antigravity\",\"modelName\":\"Example model\",\"modelVersionStatus\":\"unavailable\"}"
          }
        }
      }
    }

OpenAI Codex, in `~/.codex/config.toml`:

    [mcp_servers.papyrus-shipped]
    url = "https://newsroom.shipped.anth.us/api/mcp"
    http_headers = { "X-Papyrus-Provenance" = '{"actorKind":"agent","executionMode":"interactive","agentVendor":"OpenAI","agentProduct":"Codex","modelName":"Example model","modelVersionStatus":"unavailable"}' }

Claude Code, by command:

    claude mcp add --transport http papyrus-shipped https://newsroom.shipped.anth.us/api/mcp --header 'X-Papyrus-Provenance: {"actorKind":"agent","executionMode":"interactive","agentVendor":"Anthropic","agentProduct":"Claude Code","modelName":"Example model","modelVersionStatus":"unavailable"}'

Claude on the web, desktop and mobile, and ChatGPT: the connector forms described in `docs/mcp-connect.md` have no field for a request header, so these hosts send the object as `provenance` on each call.

### A host whose model changes

The header is fixed for the connection, and `modelName` must be a nonempty string, so a header can only name one model. When the host lets you switch models, a header naming one model is wrong after the switch. The server has no value that means "model varies": `modelVersionStatus` takes only `reported` or `unavailable`, and `unavailable` still requires a `modelName`. Do not put a made-up name there.

Instead, send `provenance` on each call with the model that is actually answering. A `provenance` argument replaces the header for that call as a whole (the two are never merged), so it must carry all six fields itself:

    {"actorKind":"agent","executionMode":"interactive","agentVendor":"Google","agentProduct":"Antigravity","modelName":"Example model","modelVersionStatus":"unavailable"}

Use `papyrus guide provenance` or `papyrus help` before configuring a session. Reads require identification and create no editorial history. The server uses the authenticated account for permissions and records its identity separately when a story changes.
