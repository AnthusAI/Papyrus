/**
 * The MCP staff app client: a site opt-in, distinct, Google-only Cognito client in the existing publication pool.
 * `tsx scripts/test-mcp-staff-client.ts [behaviour]` runs every behaviour, or the one named (the Gherkin steps run them one by one). No cloud.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { App, SecretValue, Stack } from "aws-cdk-lib";
import { Match, Template } from "aws-cdk-lib/assertions";
import { CfnIdentityPool, CfnIdentityPoolRoleAttachment, UserPool, UserPoolIdentityProviderGoogle } from "aws-cdk-lib/aws-cognito";
import { Code } from "aws-cdk-lib/aws-lambda";
import { addProspectusGoogleOnlyClient, trustClientOnIdentityPool } from "../amplify/auth/prospectus-google-client";
import { MCP_STAFF_CALLBACK_PATH, addMcpStaffClient, assertDistinctMcpClients, planMcpStaffClient } from "../amplify/auth/mcp-staff-client";
import { addMcpOAuth, planMcpOAuth } from "../amplify/mcp-oauth/resource";
import { resolveSiteBackendFeatureFlags } from "../amplify/site-backend-names";

const ACCOUNT = "9".repeat(4).repeat(3);   // a reserved-looking placeholder built at run time
const root = resolve(import.meta.dirname, "..");
const identity = { amplifyAppId: "app", brandId: "x", productionAppId: "" } as Parameters<typeof resolveSiteBackendFeatureFlags>[2];
const env = { PAPYRUS_ENABLE_MCP: "true", PAPYRUS_CONSOLE_ORIGIN: "https://newsroom.example.test", PAPYRUS_MCP_INVOKER_ROLE_ARN: `arn:aws:iam::${ACCOUNT}:role/site-compute`, PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER: "/papyrus/site/prospectus-session-sealing" };
const redirectUrls = ["https://newsroom.example.test/", "https://newsroom.example.test/newsroom"];
const callbackUrl = `https://newsroom.example.test${MCP_STAFF_CALLBACK_PATH}`;
const siteBackendSource = () => readFileSync(resolve(root, "amplify/site-backend.ts"), "utf8");

/** The auth stack of a site: pool, Google, the web client and identity pool as Amplify builds them, and the federation client. */
function authStack(withMcpClient: boolean) {
  const app = new App();
  const stack = new Stack(app, "Auth", { env: { account: ACCOUNT, region: "us-east-1" } });
  const userPool = new UserPool(stack, "UserPool");
  new UserPoolIdentityProviderGoogle(stack, "Google", { userPool, clientId: "google-client", clientSecretValue: SecretValue.unsafePlainText("google-secret") });
  const webClient = userPool.addClient("WebClient");
  const providerName = `cognito-idp.us-east-1.amazonaws.com/${userPool.userPoolId}`;
  const pool = new CfnIdentityPool(stack, "IdentityPool", { allowUnauthenticatedIdentities: true, cognitoIdentityProviders: [{ clientId: webClient.userPoolClientId, providerName, serverSideTokenCheck: false }] });
  const attachment = new CfnIdentityPoolRoleAttachment(stack, "RoleAttachment", {
    identityPoolId: pool.ref, roles: { authenticated: `arn:aws:iam::${ACCOUNT}:role/authenticated` },
    roleMappings: { mapping: { type: "Token", ambiguousRoleResolution: "AuthenticatedRole", identityProvider: `${providerName}:${webClient.userPoolClientId}` } },
  });
  const federation = addProspectusGoogleOnlyClient(stack, userPool, redirectUrls, []);
  trustClientOnIdentityPool(pool, attachment, federation.ref);
  if (withMcpClient) addMcpStaffClient(stack, userPool, { callbackUrl });
  return Template.fromStack(stack);
}
type Resource = { Properties: Record<string, any> };
const clientsOf = (template: Template) => Object.entries(template.findResources("AWS::Cognito::UserPoolClient")) as Array<[string, Resource]>;
const only = (template: Template, type: string) => Object.values(template.findResources(type))[0] as Resource;

const behaviours: Record<string, () => void> = {
  the_site_opt_in_defaults_off() {
    assert.equal(resolveSiteBackendFeatureFlags(undefined, {}, identity).mcpRenewableStaff, false);
    assert.equal(resolveSiteBackendFeatureFlags(undefined, env, identity).mcpRenewableStaff, false, "MCP alone never adds the client");
    assert.equal(resolveSiteBackendFeatureFlags(undefined, { PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF: "true" }, identity).mcpRenewableStaff, true);
    assert.equal(resolveSiteBackendFeatureFlags({ mcpRenewableStaff: false }, { PAPYRUS_ENABLE_MCP_RENEWABLE_STAFF: "true" }, identity).mcpRenewableStaff, false);
    const off = resolveSiteBackendFeatureFlags(undefined, env, identity);
    assert.equal(planMcpStaffClient(off, planMcpOAuth(true, env), false), undefined);
    assert.equal(clientsOf(authStack(false)).length, 2, "web and federation clients only: no MCP client");
    assert.match(siteBackendSource(), /planMcpStaffClient\(featureFlags, mcpPlan, /);
  },

  the_opt_in_needs_mcp_google_and_the_console_origin() {
    const noMcp = resolveSiteBackendFeatureFlags({ mcp: false, mcpRenewableStaff: true }, env, identity);
    assert.throws(() => planMcpStaffClient(noMcp, undefined, false), /needs MCP itself/);
    const on = resolveSiteBackendFeatureFlags({ mcp: true, mcpRenewableStaff: true }, env, identity);
    assert.throws(() => planMcpStaffClient(on, planMcpOAuth(true, env), true), /Google sign-in is disabled/);
    assert.deepEqual(planMcpStaffClient(on, planMcpOAuth(true, env), false), { callbackUrl }, "one exact HTTPS callback on the configured console origin");
    assert.throws(() => planMcpOAuth(true, { ...env, PAPYRUS_CONSOLE_ORIGIN: "http://newsroom.example.test" }), /HTTPS/);
  },

  the_client_is_public_google_only_code_with_rotation_and_fifteen_minute_tokens() {
    const properties = clientsOf(authStack(true)).find(([, resource]) => resource.Properties.ClientName === "papyrus-mcp-staff")![1].Properties;
    assert.equal(properties.GenerateSecret, false, "public client");
    assert.deepEqual(properties.SupportedIdentityProviders, ["Google"], "Google only: no email or password provider");
    assert.equal(properties.AllowedOAuthFlowsUserPoolClient, true);
    assert.deepEqual(properties.AllowedOAuthFlows, ["code"], "authorization code only: no implicit and no client credentials");
    assert.deepEqual(properties.AllowedOAuthScopes, ["openid", "email", "profile"]);
    assert.deepEqual(properties.CallbackURLs, [callbackUrl], "the exact configured HTTPS /mcp/callback and nothing else");
    assert.equal(properties.LogoutURLs, undefined);
    assert.deepEqual(properties.ExplicitAuthFlows, [], "no SRP, password, custom, admin or legacy refresh-token auth flow");
    assert.equal(properties.EnableTokenRevocation, true);
    assert.deepEqual(properties.RefreshTokenRotation, { Feature: "ENABLED", RetryGracePeriodSeconds: 0 });
    assert.equal(properties.AccessTokenValidity, 15);
    assert.equal(properties.IdTokenValidity, 15);
    assert.equal(properties.RefreshTokenValidity, 7);
    assert.deepEqual(properties.TokenValidityUnits, { AccessToken: "minutes", IdToken: "minutes", RefreshToken: "days" });
    assert.equal(properties.PreventUserExistenceErrors, "ENABLED");
    assert.equal(new URL(properties.CallbackURLs[0]).protocol, "https:");
  },

  no_other_client_changes_and_the_identity_pool_never_trusts_it() {
    const before = authStack(false);
    const after = authStack(true);
    const others = (template: Template) => clientsOf(template).filter(([, r]) => r.Properties.ClientName !== "papyrus-mcp-staff").map(([, r]) => JSON.stringify(r));
    assert.deepEqual(others(after), others(before), "the federation client is exactly what it was");
    assert.equal(clientsOf(after).length, clientsOf(before).length + 1);
    assert.deepEqual(only(after, "AWS::Cognito::IdentityPool").Properties.CognitoIdentityProviders, only(before, "AWS::Cognito::IdentityPool").Properties.CognitoIdentityProviders);
    assert.deepEqual(only(after, "AWS::Cognito::IdentityPoolRoleAttachment").Properties.RoleMappings, only(before, "AWS::Cognito::IdentityPoolRoleAttachment").Properties.RoleMappings);
    const trusted = [...siteBackendSource().matchAll(/trustClientOnIdentityPool\(([^)]*)\)/g)].map((match) => match[1]);
    assert.ok(trusted.length > 0 && trusted.every((call) => !/mcp/i.test(call)), "the site backend never trusts the MCP client on the identity pool");
  },

  duplicated_or_incomplete_client_settings_are_refused() {
    assert.doesNotThrow(() => assertDistinctMcpClients({ web: "web", cli: "cli", mcp: "mcp" }));
    assert.doesNotThrow(() => assertDistinctMcpClients({ web: "web", cli: undefined, mcp: "mcp" }));
    assert.throws(() => assertDistinctMcpClients({ web: "web", cli: "cli", mcp: "web" }), /different Cognito client from the Newsroom web client/);
    assert.throws(() => assertDistinctMcpClients({ web: "web", cli: "cli", mcp: "cli" }), /different Cognito client from the CLI client/);
    assert.throws(() => assertDistinctMcpClients({ web: "web", cli: "web", mcp: "mcp" }), /same client/);
    assert.throws(() => assertDistinctMcpClients({ web: undefined, cli: "cli", mcp: "mcp" }), /web client ID/);
    assert.throws(() => assertDistinctMcpClients({ web: "web", cli: "cli", mcp: " " }), /own MCP app client ID/);
    assert.match(siteBackendSource(), /assertDistinctMcpClients\(\{[^}]*web: backend\.auth\.resources\.userPoolClient\.userPoolClientId/s);
    assert.match(siteBackendSource(), /addEnvironment\("CURATION_MCP_CLIENT_ID", mcpStaffClient\.ref\)/);
  },

  the_grant_service_gets_the_reviewed_provider_configuration_server_side() {
    const plan = planMcpOAuth(true, env)!;
    const inline = Code.fromInline("def handler(event, context): return {}");
    const staff = { userPoolId: "us-east-1_Fixture", userPoolArn: `arn:aws:cognito-idp:us-east-1:${ACCOUNT}:userpool/us-east-1_Fixture`, region: "us-east-1", clientId: "mcp-client", redirectUri: callbackUrl, tokenEndpoint: "https://example.auth.us-east-1.amazoncognito.com/oauth2/token" };
    const configured = new Stack(new App(), "Oauth", { env: { account: ACCOUNT, region: "us-east-1" } });
    addMcpOAuth(configured, plan, inline, staff);
    Template.fromStack(configured).hasResourceProperties("AWS::Lambda::Function", { Environment: { Variables: {
      MCP_STAFF_USER_POOL_ID: staff.userPoolId, MCP_STAFF_REGION: "us-east-1", MCP_STAFF_CLIENT_ID: "mcp-client", MCP_STAFF_REDIRECT_URI: callbackUrl, MCP_STAFF_TOKEN_ENDPOINT: staff.tokenEndpoint } } });
    Template.fromStack(configured).hasResourceProperties("AWS::IAM::Policy", { PolicyDocument: { Statement: Match.arrayWith([
      Match.objectLike({ Action: ["cognito-idp:AdminGetUser", "cognito-idp:AdminListGroupsForUser"], Effect: "Allow", Resource: staff.userPoolArn })]) } });
    const plain = new Stack(new App(), "Oauth", { env: { account: ACCOUNT, region: "us-east-1" } });
    addMcpOAuth(plain, plan, inline);
    const functions = Object.values(Template.fromStack(plain).findResources("AWS::Lambda::Function")) as Resource[];
    assert.equal(JSON.stringify(Template.fromStack(plain).toJSON()).includes("cognito-idp:"), false, "no Cognito permission without the opt-in");
    assert.ok(functions.every((fn) => !Object.keys(fn.Properties.Environment.Variables).some((name) => name.startsWith("MCP_STAFF_"))), "without the opt-in there is no staff provider");
  },
};

const wanted = process.argv[2];
for (const name of wanted ? [wanted] : Object.keys(behaviours)) {
  assert.ok(behaviours[name], `unknown behaviour ${name}`);
  behaviours[name]();
  console.log(`ok ${name}`);
}
