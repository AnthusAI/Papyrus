import { CfnOutput, type Stack } from "aws-cdk-lib";
import { CfnUserPoolClient, CfnUserPoolIdentityProvider, type IUserPool } from "aws-cdk-lib/aws-cognito";
import type { McpOAuthPlan } from "../mcp-oauth/resource";
import type { SiteBackendFeatureFlags } from "../site-backend-names";

/**
 * The staff app client a connected MCP agent signs in on (PPY-c898ac). A person who connects an agent signs in again through the site's Google
 * provider on this client, so the tokens the private grant service holds are the agent's own and a human approval can tell them from the Newsroom's.
 *
 * It lives in the site's existing publication user pool next to the web and federation clients and is off unless the site opts in with
 * `features.mcpRenewableStaff` (`PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF`) on top of `features.mcp`. It is public and Google-only, takes the authorization
 * code grant with one exact HTTPS callback on the site's console origin, rotates its refresh token with no retry grace, and signs 15 minute access and
 * ID tokens with a seven day refresh token. Every native, password, SRP, custom, implicit and client-credentials path is left off, and the identity pool
 * does not trust it, so its tokens never become AWS credentials. PKCE S256 is applied by the grant service on every authorization request; Cognito has no
 * stack setting that forces PKCE on a public client, so it is a rule of the broker, not of the client.
 */
export const MCP_STAFF_CALLBACK_PATH = "/mcp/callback";
export const MCP_STAFF_TOKEN_VALIDITY_MINUTES = 15;
export const MCP_STAFF_REFRESH_TOKEN_VALIDITY_DAYS = 7;
export const MCP_STAFF_CLIENT_NAME = "papyrus-mcp-staff";

export type McpStaffClientPlan = { callbackUrl: string };

/** Off by default. On needs MCP itself, a Google provider and the console origin the MCP grant service is bound to. */
export function planMcpStaffClient(
  flags: Pick<SiteBackendFeatureFlags, "mcp" | "mcpRenewableStaff">,
  mcpPlan: McpOAuthPlan | undefined,
  googleDisabled: boolean,
): McpStaffClientPlan | undefined {
  if (!flags.mcpRenewableStaff) return undefined;
  if (!flags.mcp || !mcpPlan) throw new Error("Renewable MCP staff access needs MCP itself: turn on features.mcp (PAPYRUS_ENABLE_MCP) too, or turn renewable staff access off.");
  if (googleDisabled) throw new Error("Renewable MCP staff access signs in through Google on the site's user pool, so it cannot be enabled when Google sign-in is disabled.");
  return { callbackUrl: `${mcpPlan.origin}${MCP_STAFF_CALLBACK_PATH}` };
}

export function addMcpStaffClient(authStack: Stack, userPool: IUserPool, plan: McpStaffClientPlan): CfnUserPoolClient {
  const client = new CfnUserPoolClient(authStack, "McpStaffClient", {
    userPoolId: userPool.userPoolId,
    clientName: MCP_STAFF_CLIENT_NAME,
    generateSecret: false,
    supportedIdentityProviders: ["Google"],
    allowedOAuthFlowsUserPoolClient: true,
    allowedOAuthFlows: ["code"],
    allowedOAuthScopes: ["openid", "email", "profile"],
    callbackUrLs: [plan.callbackUrl],
    explicitAuthFlows: [],
    enableTokenRevocation: true,
    preventUserExistenceErrors: "ENABLED",
    refreshTokenRotation: { feature: "ENABLED", retryGracePeriodSeconds: 0 },
    accessTokenValidity: MCP_STAFF_TOKEN_VALIDITY_MINUTES,
    idTokenValidity: MCP_STAFF_TOKEN_VALIDITY_MINUTES,
    refreshTokenValidity: MCP_STAFF_REFRESH_TOKEN_VALIDITY_DAYS,
    tokenValidityUnits: { accessToken: "minutes", idToken: "minutes", refreshToken: "days" },
  });
  const googleProviders = authStack.node.findAll()
    .filter((construct): construct is CfnUserPoolIdentityProvider => construct instanceof CfnUserPoolIdentityProvider && construct.providerName === "Google");
  for (const provider of googleProviders) client.addDependency(provider);
  new CfnOutput(authStack, "McpStaffClientId", { value: client.ref, description: "clientId of this site's MCP staff app client (no secret)" });
  return client;
}

/**
 * The agent client must be its own client: equal to the Newsroom's web client, or to the CLI's, it would be trusted as that client. Missing settings
 * are refused too. The values may be unresolved CDK tokens, so this compares them as text; two different resources never produce the same token.
 */
export function assertDistinctMcpClients(clients: { web: string | undefined; cli: string | undefined; mcp: string | undefined }): void {
  const web = (clients.web ?? "").trim();
  const mcp = (clients.mcp ?? "").trim();
  const cli = (clients.cli ?? "").trim();
  if (!web) throw new Error("Renewable MCP staff access needs the Newsroom web client ID to tell the agent client from it, and it is not set.");
  if (!mcp) throw new Error("Renewable MCP staff access needs its own MCP app client ID, and it is not set.");
  if (mcp === web) throw new Error("The MCP agent client must be a different Cognito client from the Newsroom web client.");
  if (cli && mcp === cli) throw new Error("The MCP agent client must be a different Cognito client from the CLI client.");
  if (cli && cli === web) throw new Error("The CLI client and the Newsroom web client are the same client; the CLI is either on its own client or not separated, never named twice.");
}
