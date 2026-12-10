import { AssetHashType, Duration, RemovalPolicy, Stack } from "aws-cdk-lib";
import { AttributeType, BillingMode, ProjectionType, Table, TableEncryption } from "aws-cdk-lib/aws-dynamodb";
import { ArnPrincipal, Effect, PolicyStatement } from "aws-cdk-lib/aws-iam";
import { Key } from "aws-cdk-lib/aws-kms";
import { Architecture, Code, Function as LambdaFunction, Runtime } from "aws-cdk-lib/aws-lambda";
import { execFileSync } from "node:child_process";
import { copyFileSync } from "node:fs";
import path from "node:path";
import { packageRoot } from "../functions/shared/python-bundle";

export type McpOAuthPlan = { origin: string; invokerRoleArn: string };

/**
 * The reviewed upstream staff provider, from the backend that owns the user pool: pool, the one MCP agent client, its exact callback and the token
 * endpoint. It is trusted server-side configuration of the grant service; nothing in a request can name another pool, client or redirect.
 */
export type McpStaffProvider = { userPoolId: string; userPoolArn: string; region: string; clientId: string; redirectUri: string; tokenEndpoint: string };

/** Refuse partial configuration; never infer an issuer from a request Host. */
export function planMcpOAuth(enabled: boolean, env: Record<string, string | undefined>): McpOAuthPlan | undefined {
  if (!enabled) return undefined;
  const origin = (env.PAPYRUS_CONSOLE_ORIGIN ?? env.PAPYRUS_SITE_ORIGIN ?? "").trim();
  let parsed: URL;
  try { parsed = new URL(origin); } catch { throw new Error("MCP needs a configured HTTPS console origin"); }
  if (parsed.protocol !== "https:" || parsed.origin !== origin) throw new Error("MCP needs a plain HTTPS console origin");
  const invokerRoleArn = (env.PAPYRUS_MCP_INVOKER_ROLE_ARN ?? "").trim();
  if (!/^arn:aws[a-z-]*:iam::\d{12}:role\/.+$/.test(invokerRoleArn)) throw new Error("MCP needs PAPYRUS_MCP_INVOKER_ROLE_ARN");
  // The consent and staff sign-in sealing secret: without it every consent page answers "Authorization unavailable". The app shell
  // creates it whenever cms.mcp.enabled is true (no Prospectus reader accounts needed); an older app shell must be redeployed first.
  if (!(env.PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER ?? "").trim()) {
    throw new Error("MCP needs PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER (the consent sealing secret): redeploy the site's app-shell stack, which creates it whenever cms.mcp.enabled is true");
  }
  return { origin, invokerRoleArn };
}

/** The KMS data key and AES-GCM implementation are scoped to this site's grant store. */
export function addMcpOAuth(stack: Stack, plan: McpOAuthPlan, bundledCode?: Code, staff?: McpStaffProvider): { functionArn: string; origin: string } {
  const table = new Table(stack, "Grants", { partitionKey: { name: "pk", type: AttributeType.STRING },
    billingMode: BillingMode.PAY_PER_REQUEST, timeToLiveAttribute: "expiresAt", encryption: TableEncryption.AWS_MANAGED,
    removalPolicy: RemovalPolicy.RETAIN });
  // Sparse owner index (PPY-a45a7f): only grant rows carry `owner`, so spent-refresh tombstones never appear in it. This is the
  // only GSI this table gains in this release; a deploy can add only one GSI per table, so the next one needs its own release.
  table.addGlobalSecondaryIndex({ indexName: "owner-index", partitionKey: { name: "owner", type: AttributeType.STRING },
    sortKey: { name: "approved", type: AttributeType.NUMBER }, projectionType: ProjectionType.INCLUDE, nonKeyAttributes: ["version", "sealed"] });
  const key = new Key(stack, "GrantKey", { enableKeyRotation: true, removalPolicy: RemovalPolicy.RETAIN });
  const functionDir = path.join(packageRoot, "amplify/functions/mcp-oauth");
  const code = bundledCode ?? Code.fromAsset(functionDir, { assetHashType: AssetHashType.OUTPUT, bundling: {
    image: Runtime.PYTHON_3_12.bundlingImage,
    local: { tryBundle(outputDir: string) {
      const extra = (process.env.PAPYRUS_PIP_EXTRA_ARGS ?? "").trim().split(/\s+/).filter(Boolean);
      execFileSync((process.env.PAPYRUS_PIP_PYTHON ?? "python3").trim(), ["-m", "pip", "install", "--target", outputDir,
        "--no-cache-dir", "--platform", "manylinux2014_aarch64", "--implementation", "cp", "--python-version", "3.12",
        "--only-binary=:all:", ...extra, "cryptography==46.0.5"], { stdio: "inherit" });
      for (const file of ["handler.py", "grants.py", "store.py", "staff_provider.py", "staff_upstream.py"]) copyFileSync(path.join(functionDir, file), path.join(outputDir, file));
      return true;
    } },
    command: ["bash", "-c", "echo 'MCP bundling requires pip on the build host' >&2; exit 1"],
  } });
  const fn = new LambdaFunction(stack, "GrantFunction", { runtime: Runtime.PYTHON_3_12, architecture: Architecture.ARM_64,
    handler: "handler.handler", code, timeout: Duration.seconds(staff ? 15 : 10), memorySize: 256,
    environment: { MCP_ORIGIN: plan.origin, MCP_GRANT_TABLE: table.tableName, MCP_KMS_KEY: key.keyArn,
      ...(staff ? { MCP_STAFF_USER_POOL_ID: staff.userPoolId, MCP_STAFF_REGION: staff.region, MCP_STAFF_CLIENT_ID: staff.clientId,
        MCP_STAFF_REDIRECT_URI: staff.redirectUri, MCP_STAFF_TOKEN_ENDPOINT: staff.tokenEndpoint } : {}) } });
  fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["dynamodb:GetItem", "dynamodb:PutItem"], resources: [table.tableArn] }));
  fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["dynamodb:Query"], resources: [`${table.tableArn}/index/owner-index`] }));
  key.grant(fn, "kms:GenerateDataKey", "kms:Decrypt");
  // Staff renewal reads only this site's pool: enabled state and current groups of one user, never a write and never another pool.
  if (staff) fn.addToRolePolicy(new PolicyStatement({ effect: Effect.ALLOW, actions: ["cognito-idp:AdminGetUser", "cognito-idp:AdminListGroupsForUser"], resources: [staff.userPoolArn] }));
  fn.addPermission("SiteComputeInvoke", { principal: new ArnPrincipal(plan.invokerRoleArn), action: "lambda:InvokeFunction" });
  return { functionArn: fn.functionArn, origin: plan.origin };
}
