import { createMcpHandler, type McpTool, type McpToolResult } from './transport';
import { invokeMcpOAuth, mcpOAuthConfig } from './oauth-runtime';
import { listMcpAppResources, readMcpAppResource, withMcpAppMetadata } from './apps';
import { readAmplifyOutputsFile } from '../amplify-outputs-path';

type Config = { functionArn: string; appsEnabled?: boolean; allowedOrigins?: string[]; previewDomains?: string[]; uploadOrigin?: string };
type DomainPrincipal = { kind: 'staff'; subject: string; idToken: string } | { kind: 'reader'; siteSubject: string };
type DomainRequest = { operation: 'list' | 'call'; principal: DomainPrincipal; name?: string; arguments?: Record<string, unknown> };
type Options = { oauth?: ReturnType<typeof mcpOAuthConfig>; domain?: Config | null; verify?: typeof invokeMcpOAuth; invoke?: (arn: string, request: DomainRequest) => Promise<unknown> };

function domainConfig(): Config | null {
  return toolsConfigFrom(readAmplifyOutputsFile());
}
/** The tools entry of the deployment outputs, or null when it is missing or names anything it should not (a function that is not a Lambda ARN, a storage host wider than one bucket). */
export function toolsConfigFrom(outputs: unknown): Config | null {
  const config = (outputs as { custom?: { mcpTools?: Config } } | null)?.custom?.mcpTools;
  return config && typeof config.functionArn === "string" && /^arn:aws[a-z-]*:lambda:[a-z0-9-]+:\d{12}:function:.+$/.test(config.functionArn)
    && (config.uploadOrigin === undefined || isStorageOrigin(config.uploadOrigin)) ? config : null;
}
/** The storage host the app may connect to: an exact HTTPS origin of an S3 bucket's regional address, nothing wider (PPY-c08b0b). */
export function isStorageOrigin(value: unknown): value is string {
  if (typeof value !== "string") return false;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && url.origin === value && /^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]\.s3\.[a-z0-9-]+\.amazonaws\.com(\.cn)?$/.test(url.hostname);
  } catch { return false; }
}
/** A failure of the tools function itself, worded for the caller: the transport shows its message and logs it, where any other error stays a bare internal error. */
export class ToolsServiceFailure extends Error { name = "ToolsServiceFailure"; }
function parsedFunctionError(text: string): string {
  try {
    const body = JSON.parse(text) as { errorType?: unknown; errorMessage?: unknown };
    return [body.errorType, body.errorMessage].filter(part => typeof part === 'string').join(': ').slice(0, 200);
  } catch { return ''; }
}
async function invokeDomain(arn: string, request: DomainRequest): Promise<unknown> {
  const { LambdaClient, InvokeCommand } = await import('@aws-sdk/client-lambda');
  const response = await new LambdaClient({ region: arn.split(':')[3] }).send(new InvokeCommand({ FunctionName: arn, InvocationType: 'RequestResponse', Payload: Buffer.from(JSON.stringify(request)) }));
  const text = response.Payload ? Buffer.from(response.Payload).toString('utf8') : '';
  if (response.FunctionError || !response.Payload) {
    const detail = parsedFunctionError(text);
    throw new ToolsServiceFailure(`The tools function did not answer: ${response.FunctionError ?? 'it returned no payload'}${detail ? ` (${detail})` : ''}.`);
  }
  try { return JSON.parse(text); } catch { throw new ToolsServiceFailure('The tools function answered with something that is not JSON.'); }
}
const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);

/** Build from trusted deployment outputs, never the incoming Host header. */
export function createSiteMcpHandler(options: Options = {}) {
  const oauth = options.oauth === undefined ? mcpOAuthConfig() : options.oauth;
  const domain = options.domain === undefined ? domainConfig() : options.domain;
  const invoke = options.invoke ?? invokeDomain;
  const list = async (principal: DomainPrincipal): Promise<McpTool[]> => {
    if (!domain) throw new Error('MCP tools are not configured');
    const result = await invoke(domain.functionArn, { operation: 'list', principal });
    if (!isObject(result) || !Array.isArray(result.tools) || !result.tools.every((tool: unknown) => isObject(tool) && typeof tool.name === 'string' && isObject(tool.inputSchema))) throw new Error('Invalid MCP tools response');
    return domain.appsEnabled ? (result.tools as McpTool[]).map(withMcpAppMetadata) : result.tools as McpTool[];
  };
  return createMcpHandler<DomainPrincipal>({
    enabled: !!oauth && !!domain,
    resourceMetadataUrl: oauth ? `${oauth.origin}/api/mcp/oauth/resource` : undefined,
    verifyBearer: async token => {
      if (!oauth) return null;
      const result = await (options.verify ?? invokeMcpOAuth)({ operation: 'verify', token, resource: `${oauth.origin}/api/mcp` });
      if (!('principal' in result)) throw new Error('Invalid verification response');
      const principal = result.principal;
      if (principal === null) return null;
      if (principal.kind === 'reader') return { kind: 'reader', siteSubject: principal.siteSubject };
      if (!principal.idToken) throw new Error('Invalid staff identity');
      return { kind: 'staff', subject: principal.subject, idToken: principal.idToken };
    },
    allowedOrigins: domain?.allowedOrigins,
    listTools: list,
    callTool: async (principal, name, args) => {
      if (!domain) throw new Error('MCP tools are not configured');
      const result = await invoke(domain.functionArn, { operation: 'call', principal, name, arguments: args });
      if (!isObject(result) || !Array.isArray(result.content)) throw new Error('Invalid MCP tool result');
      // The view's name and commands travel in _meta.papyrus; a host without Apps gets the tool result unchanged.
      if (!domain.appsEnabled && isObject(result._meta)) {
        const { papyrus: _papyrus, ...rest } = result._meta;
        const { _meta: _all, ...others } = result;
        return (Object.keys(rest).length ? { ...others, _meta: rest } : others) as McpToolResult;
      }
      return result as McpToolResult;
    },
    ...(domain?.appsEnabled ? { listResources: async () => listMcpAppResources({ uploadOrigin: domain.uploadOrigin, previewDomains: domain.previewDomains }), readResource: async (_principal: DomainPrincipal, uri: string) => readMcpAppResource(uri, { uploadOrigin: domain.uploadOrigin, previewDomains: domain.previewDomains }) } : {}),
  });
}
