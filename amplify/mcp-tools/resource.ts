import { Duration, Stack } from 'aws-cdk-lib';
import { ArnPrincipal, PolicyStatement } from 'aws-cdk-lib/aws-iam';
import { Architecture, Code, Function as LambdaFunction, Runtime } from 'aws-cdk-lib/aws-lambda';
import { execFileSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { packageRoot, pythonLambdaCode, type SiteBundleFile } from '../functions/shared/python-bundle';
import type { McpOAuthPlan } from '../mcp-oauth/resource';
import { siteApiEnvironment } from '../site-api-access';
import { systemReadSettings, type SystemReadInput } from './system-read-access';

/** Reader actions use the public site's host, not the CMS origin. */
export function readerPublication(origin: string | undefined): string {
  try {
    const url = new URL(origin ?? '');
    return url.protocol === 'https:' && url.origin === origin ? url.host : '';
  } catch { return ''; }
}

export function mcpBrowserOptions(env: Record<string, string | undefined>) {
  const appsEnabled = env.PAPYRUS_MCP_APPS === 'true';
  const origins = (env.PAPYRUS_MCP_ALLOWED_ORIGINS ?? '').split(',').map(value => value.trim()).filter(Boolean);
  for (const origin of origins) {
    let url: URL;
    try { url = new URL(origin); } catch { throw new Error('MCP browser origins must be exact HTTPS origins'); }
    if (url.protocol !== 'https:' || url.origin !== origin || url.username || url.password || origin.includes('*')) throw new Error('MCP browser origins must be exact HTTPS origins');
  }
  return { appsEnabled, allowedOrigins: [...new Set(origins)] };
}

/** The origin of the addresses an upload slot gives: the storage bucket's regional virtual-hosted address, the form the upload function's S3 client signs
 *  (`amplify/functions/model-attachment-upload`). The MCP App may connect to this one host to put a picture (PPY-c08b0b, lib/mcp/apps.ts). */
export function storageUploadOrigin(bucketName: string, region: string, urlSuffix = 'amazonaws.com'): string {
  return `https://${bucketName}.s3.${region}.${urlSuffix}`;
}

/** The `custom.mcpTools` entry in amplify_outputs.json: plain values only. The function itself is a construct, which cannot be written as JSON. */
export function mcpToolsOutput(tools: { functionArn: string }, env: Record<string, string | undefined>, uploadOrigin?: string, previewDomains: string[] = []) {
  return { functionArn: tools.functionArn, ...mcpBrowserOptions(env), ...(uploadOrigin ? { uploadOrigin } : {}), ...(previewDomains.length ? { previewDomains } : {}) };
}

/** Where in the bundle the site's settings sit: the directory `papyrus_content.site_settings` looks in beside the package (`BUNDLED_SITE_DIRECTORY`). */
export const BUNDLED_SITE_SETTINGS = 'site_static/projection.json';

/**
 * The site's own `projection.json` as a file of the tools function's bundle, or nothing when the site has no static directory or no such file (a shared stack serves many sites and names none).
 * The story checks (`stories check-lenses`: the share, search and agent tags, the site's own addresses) judge a Story against these settings, so the hosted tool reads the same file the CLI reads in the site's
 * checkout (`papyrus_content/site_settings.py`). It is a file in the bundle, never an environment variable: Lambda caps the environment at 4 KB (`functions/shared/bundled-environment.ts`).
 */
export function mcpSiteSettingsFiles(staticDir: string | undefined, baseDirectory: string = process.cwd()): SiteBundleFile[] | undefined {
  if (staticDir === undefined) return undefined;
  const settingsFile = join(staticDir, 'projection.json');
  return existsSync(resolve(baseDirectory, settingsFile)) ? [{ from: settingsFile, to: BUNDLED_SITE_SETTINGS }] : undefined;
}

/** Only the site's compute role can hand a verified principal to this function. */
export function addMcpTools(stack: Stack, plan: McpOAuthPlan, options: { endpoint: string; tenant: string; publication: string; reader?: LambdaFunction; referenceSingleTenant?: boolean; singlePublication?: boolean; siteId?: string; publicationName?: string; storyPublishRequests?: boolean; storyDrafts?: boolean; systemReads?: SystemReadInput; siteFiles?: SiteBundleFile[] }, bundledCode?: Code) {
  const code = bundledCode ?? pythonLambdaCode({ functionDir: 'mcp-tools', modules: ['papyrus_content'], ...(options.siteFiles ? { siteFiles: options.siteFiles } : {}), checkoutExtras: outputDir => {
    const extra = (process.env.PAPYRUS_PIP_EXTRA_ARGS ?? '').trim().split(/\s+/).filter(Boolean);
    // Install the local project's declared runtime dependencies, preserving checkout source.
    execFileSync((process.env.PAPYRUS_PIP_PYTHON ?? 'python3').trim(), ['-m', 'pip', 'install', '--no-compile', '--target', outputDir, '--platform', 'manylinux2014_aarch64', '--implementation', 'cp', '--python-version', '3.12', '--only-binary=:all:', ...extra, packageRoot], { stdio: 'inherit' });
  } }, [
    'bash', '-c', 'set -euo pipefail; python3 -m pip install --no-compile --target /asset-output /asset-input; cp amplify/functions/mcp-tools/handler.py /asset-output/handler.py; cp -R src/papyrus_content/. /asset-output/papyrus_content/',
  ]);
  const fn = new LambdaFunction(stack, 'ToolsFunction', {
    runtime: Runtime.PYTHON_3_12, architecture: Architecture.ARM_64, handler: 'handler.handler', code,
    timeout: Duration.seconds(25), memorySize: 1769,   // 1,769 MB is one full vCPU: a 52 block import's checks are plain computing; the search document's entries (about 30,000 References) are held in memory
    environment: {
      ...siteApiEnvironment(options.endpoint),
      // The same site backend provisions the conditional draft mutation and Item transaction grant.
      PAPYRUS_MCP_STORY_DRAFT_ENABLED: 'true',
      // Where the newsroom console is, so an answer can give a Story's console address (stories preview show, for a host that cannot draw the layout).
      PAPYRUS_CONSOLE_URL: `${plan.origin}/newsroom`,
      ...(options.tenant ? { PAPYRUS_TENANT_ID: options.tenant } : {}),
      ...(options.reader && options.publication ? { PAPYRUS_READER_STEERING_FUNCTION: options.reader.functionName, PAPYRUS_PUBLICATION_ID: options.publication } : {}),
      // A tenant-scoped backend decides References only when it also declares that it serves one publication (docs/multi-tenancy.md).
      ...(options.referenceSingleTenant && (!options.tenant || options.singlePublication) ? { PAPYRUS_MCP_REFERENCE_SINGLE_TENANT: 'true' } : {}),
      // The names `--site` may use on the papyrus tools (docs/mcp.md): the site's host and its id, and its name.
      ...(options.publication ? { PAPYRUS_SITE_HOST: options.publication } : {}), ...(options.siteId ? { PAPYRUS_SITE_ID: options.siteId } : {}), ...(options.publicationName ? { PAPYRUS_PUBLICATION_NAME: options.publicationName } : {}),
      ...(options.tenant && options.singlePublication ? { PAPYRUS_SINGLE_PUBLICATION_BACKEND: 'true' } : {}),
      ...(options.storyPublishRequests && (!options.tenant || options.singlePublication) ? { PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED: 'true' } : {}),
      ...(options.storyDrafts ? { PAPYRUS_MCP_STORY_DRAFT_ENABLED: 'true' } : {}),
    },
  });
  // The papyrus system reads (PPY-7f1d9e): the narrow read grants and their environment, on every site with MCP.
  if (options.systemReads) {
    const reads = systemReadSettings({ ...options.systemReads, region: Stack.of(stack).region, account: Stack.of(stack).account });
    for (const [name, value] of Object.entries(reads.environment)) fn.addEnvironment(name, value);
    for (const statement of reads.statements) fn.addToRolePolicy(new PolicyStatement({ actions: statement.actions, resources: statement.resources, conditions: statement.conditions }));
  }
  fn.addPermission('SiteComputeInvoke', { principal: new ArnPrincipal(plan.invokerRoleArn), action: 'lambda:InvokeFunction' });
  if (options.reader && options.publication) options.reader.grantInvoke(fn);
  return { functionArn: fn.functionArn, fn };
}
