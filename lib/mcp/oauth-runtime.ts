import { readAmplifyOutputsFile } from "../amplify-outputs-path";

/** A renewable staff grant never discloses the upstream access token: only the fresh ID token the private staff handler needs. */
export type McpPrincipal = { kind: "staff"; subject: string; accessToken?: string; idToken: string; expiresAt?: number }
  | { kind: "reader"; siteSubject: string };
export type McpOAuthRequest =
  | { operation: "verify"; token: string; resource: string }
  | { operation: "exchange"; code: string; client: string; redirect: string; resource: string; verifier: string }
  | { operation: "refresh"; token: string; client: string; resource: string }
  | { operation: "revoke"; token: string; client: string }
  | { operation: "list"; kind: "staff" | "reader"; subject: string; cursor?: string }
  | { operation: "disconnect"; kind: "staff" | "reader"; subject: string; grant: string }
  | { operation: "issue_staff"; client: string; redirect: string; resource: string; challenge: string; transaction_id: string; upstream_code: string; upstream_verifier: string; nonce: string }
  | { operation: "issue"; client: string; redirect: string; resource: string; challenge: string; principal: McpPrincipal; upstream_expiry: number; transaction_id: string }
  | { operation: "pending_create"; client: string; redirect: string; resource: string; challenge: string; host_state: string; client_name: string }
  | { operation: "pending_read" | "pending_provider_start" | "pending_deny"; handle: string }
  | { operation: "pending_provider_complete"; handle: string; provider_state: string; upstream_code: string }
  | { operation: "pending_approve"; handle: string; kind: "staff" | "reader"; principal?: McpPrincipal; upstream_expiry?: number };
export type McpConnection = { id: string; client: string; approved: number; expires: number; state: "active" | "pending" | "expired" | "revoked" };
export type PendingView = { client: string; client_name: string; redirect: string; resource: string; host_state: string; csrf: string; status: "open" | "signed_in"; identity: { kind: "staff" | "reader"; subject: string } | null; expires: number };
export type McpOAuthResult = { principal: McpPrincipal | null } | { code: string } | { handle: string } | PendingView
  | { connections: McpConnection[]; next: string | null } | { disconnected: true } | { error: "not_found" } | { provider_state: string; nonce: string; code_challenge: string }
  | { access_token: string; refresh_token: string; token_type: "Bearer"; expires_in: number }
  | { error: "invalid_grant" | "invalid_request" | "invalid_client" | "sign_in_refused" | "not_permitted" } | Record<string, never>;
export type McpOAuthConfig = { functionArn: string; origin: string };

type Options = { readOutputs?: () => { custom?: { mcpOAuth?: McpOAuthConfig } } | null;
  invoke?: (arn: string, request: McpOAuthRequest) => Promise<unknown> };

export function mcpOAuthConfig(options: Options = {}): McpOAuthConfig | null {
  const outputs = (options.readOutputs ?? (() => readAmplifyOutputsFile() as ReturnType<NonNullable<Options["readOutputs"]>>))();
  const config = outputs?.custom?.mcpOAuth;
  if (!config || !/^arn:aws[a-z-]*:lambda:[a-z0-9-]+:\d{12}:function:.+$/.test(config.functionArn)) return null;
  try { const url = new URL(config.origin); if (url.protocol !== "https:" || url.origin !== config.origin) return null; }
  catch { return null; }
  return config;
}

async function invokeLambda(arn: string, request: McpOAuthRequest): Promise<unknown> {
  const { InvokeCommand, LambdaClient } = await import("@aws-sdk/client-lambda");
  const region = arn.split(":")[3];
  const response = await new LambdaClient({ region }).send(new InvokeCommand({ FunctionName: arn, InvocationType: "RequestResponse", Payload: Buffer.from(JSON.stringify(request)) }));
  if (response.FunctionError || !response.Payload) throw new Error("MCP OAuth service failed");
  return JSON.parse(Buffer.from(response.Payload).toString("utf8"));
}

function isResult(operation: McpOAuthRequest["operation"], result: unknown): result is McpOAuthResult {
  if (!result || typeof result !== "object" || Array.isArray(result)) return false;
  const value = result as Record<string, unknown>;
  if (value.error === "invalid_grant" || value.error === "invalid_request" || value.error === "invalid_client") return true;
  if (operation === "pending_approve" && (value.error === "sign_in_refused" || value.error === "not_permitted")) return true;
  if (operation === "disconnect") return value.disconnected === true || value.error === "not_found";
  if (operation === "list") return (value.next === null || typeof value.next === "string") && Array.isArray(value.connections)
    && value.connections.every((c: Record<string, unknown>) => !!c && typeof c.id === "string" && typeof c.client === "string" && Number.isSafeInteger(c.approved) && Number.isSafeInteger(c.expires)
      && ["active", "pending", "expired", "revoked"].includes(c.state as string));
  if (operation === "revoke") return Object.keys(value).length === 0;
  const text = (key: string) => typeof value[key] === "string" && (value[key] as string).length > 0;
  if (operation === "pending_create") return text("handle");
  if (operation === "pending_read" || operation === "pending_provider_complete") {
    const identity = value.identity as Record<string, unknown> | null;
    return text("client") && text("client_name") && text("redirect") && text("resource") && typeof value.host_state === "string" && text("csrf") && (value.status === "open" || value.status === "signed_in")
      && typeof value.expires === "number" && (identity === null || (!!identity && typeof identity === "object" && (identity.kind === "staff" || identity.kind === "reader") && typeof identity.subject === "string"));
  }
  if (operation === "pending_provider_start") return text("provider_state") && text("nonce") && text("code_challenge");
  if (operation === "issue" || operation === "issue_staff" || operation === "pending_approve") return typeof value.code === "string" && value.code.length > 0;
  if (operation === "verify") {
    if (value.principal === null) return true;
    if (!value.principal || typeof value.principal !== "object") return false;
    const principal = value.principal as Record<string, unknown>;
    return principal.kind === "staff" ? typeof principal.subject === "string" && !!principal.subject && (principal.accessToken === undefined || (typeof principal.accessToken === "string" && !!principal.accessToken)) && typeof principal.idToken === "string" && !!principal.idToken
      : principal.kind === "reader" && typeof principal.siteSubject === "string" && /^ss1_[A-Za-z0-9_-]{43}$/.test(principal.siteSubject);
  }
  return typeof value.access_token === "string" && !!value.access_token && typeof value.refresh_token === "string" && !!value.refresh_token
    && value.token_type === "Bearer" && typeof value.expires_in === "number" && Number.isSafeInteger(value.expires_in) && value.expires_in > 0;
}

/** A null principal is an invalid token; exceptions mean unavailable and must be mapped to 503. */
export async function invokeMcpOAuth(request: McpOAuthRequest, options: Options = {}): Promise<McpOAuthResult> {
  const config = mcpOAuthConfig(options);
  if (!config) throw new Error("MCP OAuth is not configured");
  const result = await (options.invoke ?? invokeLambda)(config.functionArn, request);
  if (!isResult(request.operation, result)) throw new Error("MCP OAuth returned an invalid response");
  return result;
}
