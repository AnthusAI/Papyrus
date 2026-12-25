# The hosted MCP server

The hosted MCP server lets an AI client work on one publication as the person who connected it. A person signs in with OAuth, the client gets the papyrus tools, and every tool acts with that person's authority and no more. Agents cannot publish or approve their own work.

Documentation: [Site MCP service](../../docs/mcp.md), [MCP OAuth](../../docs/mcp-oauth.md), [MCP publish requests](../../docs/mcp-publish-requests.md), [MCP host trial](../../docs/mcp-host-trial.md)
Guide: `papyrus guide getting-started`

## Connecting a client

A person grants an MCP client access to one publication, and can see and revoke the connections.

- [A person grants an MCP client access to one publication](mcp-oauth.feature)
- [A publication opts in to a private grant service](mcp-oauth-hosting.feature)
- [A person manages their agent connections](mcp-connections.feature)
- [Distinguish a connected agent from the person who approves](mcp-agent-identity.feature)

## Staff sign-in and renewal

Staff connections renew beyond the first sign-in token.

- [A site opts in to a distinct MCP staff sign-in client](mcp-staff-client.feature)
- [Verify the staff provider's tokens against one pool and client](mcp-staff-provider.feature)
- [Renew a connected staff identity](mcp-staff-renewal.feature)
- [Connecting an AI client as staff does not fail on a reused sign-in](mcp-staff-sign-in-freshness.feature)

## The tools an agent is given

Two tools, one command grammar, acting with the person's authority.

- [Agents use one command grammar through two tools](mcp-unified-tools.feature)
- [One command line gives the same result on the command line and on the papyrus tool](cli-mcp-parity.feature)
- [Site tools act with the authority of the person behind them](mcp-domain-tools.feature)
- [Agents ask which site they are on and what needs a person today](mcp-sites-and-today.feature)
- [The papyrus tool names the view that draws its result](mcp-views.feature)
- [A Story draft in the site's layout](story-preview.feature)
- [Agents run automation and distribution through the grammar](mcp-unified-automation.feature)
- [Agents work with pictures, figures and guidelines](mcp-visual-commands.feature)
- [An agent with only the connector makes a picture](mcp-images-generate.feature)
- [An agent that could not fetch a file asks the person for it](mcp-files-request.feature)
- [An editor or an agent attaches a PDF to a Reference](mcp-reference-pdf-attach.feature)
- [Skills come from one place](skills-one-source.feature)

## Safety rules for writes

Agents write carefully and ask people to decide.

- [An agent saves Story drafts without overwriting anyone's work](mcp-story-version-safety.feature)
- [A Reference decision is scoped to the backend and the version shown](mcp-reference-decision-scope.feature)
- [An agent asks a person to approve publishing a Story](mcp-publish-request.feature)
- [Only the admin group reads the system through the papyrus tool](mcp-system-read.feature)

## Developing the server

- [A developer runs the hosted MCP server on their own machine](mcp-local-development.feature)
