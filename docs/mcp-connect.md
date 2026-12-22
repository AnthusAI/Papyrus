# Connect your newsroom to Claude and other AI tools

This guide is for editors. It shows how to add your site's MCP server to an AI tool, sign in once, and start working on your newsroom by asking for what you want. Operators who turn the server on for a site should read [Site MCP service](mcp.md) and [MCP OAuth](mcp-oauth.md).

## What you get

Once connected, the AI tool can work on your newsroom with your own account and your own permissions. It gets two tools:

- `papyrus` reads: today's work, stories, references, reviews, concepts.
- `papyrus_write` changes something: saving a new version of a story, filing or curating a reference, answering a review.

An agent signed in as an editor publishes as that editor does. `stories publish` runs the site's checks and publishes the version; the signed-in session is the approval where the site requires one. `stories request-publish` is the same request in one call: it publishes where no approval is needed and where the session's approval stands. Only an unattended scheduled run, under the site's agent policy, waits for a person.

Ask the tool to run `help` first. It lists the commands your site offers, and the same grammar works in the [command line](operator-cli.md).

Things to ask first:

- "What needs me today?"
- "What stories are there now?"
- "Were there references filed today?"

When the tool saves or changes something, it should give you a link that opens that exact item in the newsroom console. Review the draft there.

## Find your site's address

Each site has its own server, at `/api/mcp` on the site's console address (the address you sign in to as an editor). Nothing is shared between sites, so add one connection for each site you work on.

| Site | Server address |
| --- | --- |
| Shipped | `https://newsroom.shipped.anth.us/api/mcp` |
| Threat Intelligence | `https://threat-intelligence.anth.us/api/mcp` |
| Machines on Machines | `https://newsroom.machines-on-machines.anth.us/api/mcp` |
| Distinctive Mark | `https://distinctive-mark.com/api/mcp` |
| Anth.us | `https://newsroom.anth.us/api/mcp` |

Checked on 11 December 2026: each address answers an unsigned request with `401`, and each site's `/.well-known/oauth-authorization-server` advertises client ID metadata document support. A site of your own uses its console origin: if you sign in to the newsroom at `https://newsroom.example.test/newsroom`, the server is `https://newsroom.example.test/api/mcp`. An administrator can tell you the address.

The examples below use Shipped. Replace the address with your site's.

## How sign-in works

There is no client ID or secret to enter. The AI tool identifies itself with a Client ID Metadata Document (CIMD): an HTTPS address that the tool's maker hosts, which tells the site the tool's name and where to send you back. Papyrus supports no other way to register: it has no dynamic client registration and no list of client IDs. A tool that can use a metadata address connects. A tool that needs dynamic client registration or a pre-registered ID cannot connect today.

When you add the server, the tool opens your browser at the site's consent page:

1. Sign in to the newsroom with Google, if the page asks.
2. Check the app name and the host the description came from. The page says the app describes itself and is not verified.
3. Check the callback address. If it is an app on your computer, the page says so, and that is normal for command-line tools.
4. Choose **Allow**.

You return to the tool, and it lists `papyrus` and `papyrus_write`. If you are not signed in as newsroom staff, the tool connects but has no staff tools (see Troubleshooting).

## Which tools work

Status labels:

- **Verified**: we connected it to a live site.
- **Expected to work**: the tool's own documentation says it supports client ID metadata documents. We have not tried it ourselves.
- **Not confirmed**: we found no statement of CIMD support in the tool's documentation. It may not connect.

| Tool | Status | Source |
| --- | --- | --- |
| Claude on web, desktop and mobile (custom connector) | Verified on all five sites (Shipped, Machines on Machines, Threat Intelligence, Distinctive Mark, Anth.us), 11 December 2026 | [Add a connector that isn't in the directory](https://claude.com/docs/connectors/custom/add-unlisted.md), [Authentication for connectors](https://claude.com/docs/connectors/building/authentication.md) |
| Claude Code | Expected to work | [Authentication for connectors](https://claude.com/docs/connectors/building/authentication.md), [MCP in Claude Code](https://code.claude.com/docs/en/mcp) |
| ChatGPT (custom MCP plugin) | Expected to work | [ChatGPT developer mode](https://developers.openai.com/api/docs/guides/developer-mode.md), [Developer mode, apps and full MCP client support](https://help.openai.com/en/articles/12584461-developer-mode-apps-and-full-mcp-client-support-in-chatgpt) |
| OpenAI Codex | Verified on Shipped, 11 December 2026 | [Codex MCP](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) |
| VS Code (GitHub Copilot) | Expected to work | [MCP developer guide](https://code.visualstudio.com/api/extension-guides/ai/mcp.md) |
| Google Antigravity | Verified on Shipped (local app), 11 December 2026; not Remote Agents | [Antigravity MCP](https://antigravity.google/docs/mcp) |
| Cursor | Not confirmed | [Cursor forum: CIMD support plans and timelines](https://forum.cursor.com/t/mcp-oauth-cimd-support-plans-and-timelines/148096) |
| Gemini CLI | Not confirmed | [MCP servers with Gemini CLI](https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/tools/mcp-server.md) |

The [MCP extension support matrix](https://modelcontextprotocol.io/extensions/client-matrix) does not track CIMD, so it is not a source for these labels.

## Claude on web, desktop and mobile

Status: **Verified.** Custom connectors work on Free, Pro, Max, Ultra, Team and Enterprise plans; Free allows one custom connector. Claude connects to the server from Anthropic's infrastructure, so the site's console must be reachable on the public internet (the sites above are).

On a Free, Pro, Max or Ultra plan:

1. Open [Customize > Connectors](https://claude.ai/customize/connectors) in Claude.
2. Select **Add**, then **Add custom connector**.
3. Enter the server address, for example `https://newsroom.shipped.anth.us/api/mcp`, and a name such as "Shipped newsroom". Select **Continue**.
4. If the dialog shows an **OAuth client** choice, keep the option Claude selected: **Claude's OAuth client (CIMD)** or **Use Claude's published identity**. Do not enter a client ID or secret.
5. Select **Add**, then **Connect**, and finish the consent page above.

On a Team or Enterprise plan, an Owner adds the connector for the organization, and on Enterprise a member whose custom role includes managing the organization's libraries can also. Go to [Organization settings > Connectors](https://claude.ai/admin-settings/connectors), add the custom connector with the same address and settings, and choose **Web** if asked for a type. Then each editor opens [their connectors](https://claude.ai/customize/connectors/yours), finds the connector labelled custom, selects **Connect** and signs in to the newsroom themselves. If you are not an Owner, ask one to add it.

In a chat, the **+** menu has a toggle for each connector. Turn the newsroom on for the conversation, then ask "Run help on papyrus."

## Claude Code

Status: **Expected to work.**

1. In a terminal, run:

   ```
   claude mcp add --transport http papyrus-shipped https://newsroom.shipped.anth.us/api/mcp
   ```

   Do not pass `--client-id`.
2. Start Claude Code, run `/mcp`, select the server and follow the browser steps. Without a local browser, run `claude mcp login papyrus-shipped --no-browser`, open the printed address on another device, and paste the full redirect address back.
3. Finish the consent page. Claude Code's callback is an app on your computer, so the page shows its warning.

`claude mcp logout papyrus-shipped` clears stored credentials.

## ChatGPT

Status: **Expected to work.** OpenAI's help article says custom MCP servers are available on ChatGPT Business and Enterprise or Edu workspaces, on the web only. Business admins and owners create and publish them; on Enterprise or Edu, selected members can create connections but only admins and owners can publish. ChatGPT can use CIMD "when the authorization server advertises support and the app creator chooses CIMD", so choose that registration option, not dynamic registration. Admins grant the permission **Create plugins with MCPs** in workspace settings. Our sites accept public clients only; OpenAI documents that ChatGPT's CIMD path supports that method.

1. On the web, open **Plugins**, select the plus button, then **Add custom MCP server**.
2. Enter a name and the server address, and choose **OAuth** for authentication. If the form asks how ChatGPT identifies itself, choose the client ID metadata document option, not dynamic registration; we have not seen this form ourselves.
3. Read the risk warning, select **I understand and want to continue**, then **Create as a plugin**.
4. Install the plugin from your personal plugins or your workspace, and finish the consent page.

ChatGPT's deep research and company knowledge use custom servers for reading only, so use a regular chat for anything that writes.

## OpenAI Codex

Status: **Verified** on Shipped, 11 December 2026 (`codex mcp add`, then `codex mcp login`). Codex documents support for both CIMD and dynamic client registration, so make sure no client ID is configured and it picks CIMD.

1. Add the server, by command or in `~/.codex/config.toml`:

   ```
   codex mcp add papyrus-shipped --url https://newsroom.shipped.anth.us/api/mcp
   ```

   ```toml
   [mcp_servers.papyrus-shipped]
   url = "https://newsroom.shipped.anth.us/api/mcp"
   ```

   Do not add an `oauth.client_id`.
2. Run `codex mcp login papyrus-shipped`. On a machine without a browser, add `--no-browser`, open the printed address elsewhere and paste the full redirect address back.
3. If Codex tried another registration method, run `codex mcp login papyrus-shipped --oauth-client-registration cimd`.

## VS Code (GitHub Copilot)

Status: **Expected to work.** VS Code uses a client ID metadata document only when no client ID is configured and it has no saved registration for the server, and only when the server advertises support, which ours do.

1. Run **MCP: Add Server** from the Command Palette, choose the HTTP option, and enter the server address.
2. Give the server an ID such as `papyrus-shipped`, and choose where to keep it (your user settings, so it stays out of any shared repository file).
3. When VS Code asks to authenticate, allow it and finish the consent page.
4. Open Copilot chat in agent mode and turn the server's tools on.

Do not put a client ID in the configuration.

## Google Antigravity

Status: **Verified** on Shipped in the local app, 11 December 2026; expected to work in the IDE and CLI. The local app has no screen for adding a server, so edit the config file below and restart the app. Antigravity's documentation says Remote Agents use dynamic registration or a pre-registered client instead, so they cannot connect to Papyrus.

1. Add an entry to `~/.gemini/config/mcp_config.json` (or `.agents/mcp_config.json` in a workspace). In the IDE, use the agent panel menu, **MCP Servers**, **Manage MCP Servers**, **View raw config**. In the CLI, use `/mcp` or `agy mcp add --type http`.

   ```json
   {
     "mcpServers": {
       "papyrus-shipped": { "serverUrl": "https://newsroom.shipped.anth.us/api/mcp" }
     }
   }
   ```

   Do not add an `oauth` block.
2. Authenticate from the app's MCP Servers section, or select the server in `/mcp` in the CLI, and finish the consent page. If asked, paste the authorization code.

## Cursor and Gemini CLI

Both are **Not confirmed**. Cursor's documentation describes dynamic registration and a static client ID, and a thread on its forum (last staff reply 13 May 2026) says there is no timeline for CIMD. Gemini CLI's documentation describes dynamic registration and a configured `clientId`, and does not mention CIMD. Papyrus has neither dynamic registration nor a pre-registered ID, so these tools are likely to fail at sign-in. You can try one: if it reports "Incompatible auth server" or "does not support dynamic client registration", it cannot connect yet. Do not work around this by entering a made-up client ID.

## Adding a picture a tool cannot fetch

A picture behind a sign-in, on your computer or in a chat attachment is a file the agent cannot fetch. It should say so plainly and run `files request` rather than ask you for a workaround. The picture reaches the site as a private candidate (nothing is public until the agent applies it) in one of two ways:

- **In the Papyrus app**, in a host that draws it: an upload view takes the picture you drop or choose, asks who made it (or lets you say it is ours), sends it straight to the site's own storage and tells the agent the candidate's id. The agent opens it by running `files request`.
- **In a host without Apps**, `files request` answers with one line, and you run it on the command line, where the file is: `papyrus images candidates create --story <story> --image-type <type> --file <path> --ours` (or `--credit "<who made it>"`). The upload view gives you this line itself when your host does not let the app reach the site's storage.

Only pictures are taken this way so far. `files request --accept pdf` and `--accept text` are refused as not built yet (PPY-c08b0b). For a PDF or a transcript, attach it or paste it in the chat itself: the agent works from it there, and Papyrus does not store it.

## Troubleshooting

**"This app could not be verified."** The site could not read the tool's metadata document, the document did not match, or the tool asked to return to an address the document does not list. Nothing was sent to the tool. Check the tool is on the table above, try again, and if it keeps happening tell an administrator which tool and version you used.

**An old connection will not refresh.** Connections made before the move to client ID metadata documents used fixed client IDs (`claude`, `claude-code`, `codex`, `antigravity`) that no longer exist. Remove the connection and add it again once, and do not enter the old ID. In Claude, remove the connector (Owners do this in Organization settings > Connectors on Team and Enterprise) and add it again; Claude does not let you change authentication settings on an existing connector. In Claude Code, run `claude mcp remove papyrus-shipped` and add it again. In Codex, delete the `oauth.client_id` and `callback_url` lines and log in again. In Antigravity, delete the `oauth` block.

**The tool list is stale or a tool is missing.** Disconnect and reconnect, or start a new chat or session. In Claude, check the connector is on in the **+** menu.

**You can sign in but the tools say you are not staff.** Your account needs the editor or admin group on that site. Ask an administrator to add you. A reader account gets only the small reader tools.

**The browser shows a loopback warning on the consent page.** That is expected for apps that run on your computer. If the callback is not an app you just opened, choose Deny.

**Claude cannot reach the server.** Claude connects from Anthropic's network. A console behind a firewall must allow it.

**Tokens expire.** An access token lasts at most 15 minutes and the connection renews it until your newsroom sign-in session ends. After that the tool asks you to authorize again.

## Facts for operators

- The server is `<console origin>/api/mcp`, over Streamable HTTP, with OAuth authorization code and PKCE. Discovery is at `/.well-known/oauth-authorization-server` and `/api/mcp/oauth/resource`.
- Metadata advertises `client_id_metadata_document_supported: true` and token authentication method `none`. Claude only selects CIMD when it sees both, so do not remove either.
- There is no registration endpoint and no list of clients. See [MCP OAuth](mcp-oauth.md#client-id-metadata-documents) for what the consent page checks and why a client can be refused.
