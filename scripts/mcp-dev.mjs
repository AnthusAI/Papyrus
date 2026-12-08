#!/usr/bin/env node
/**
 * `npm run mcp:dev`: the hosted MCP server on this machine, with no deploy per change.
 *
 * It starts `next dev` over HTTPS on https://localhost:3001 and one Python process that stands in for the three AWS calls the MCP routes make
 * (the grant function, the tools function, and the consent-sealing secret in SSM). Both sides run the deployed handlers; see docs/mcp.md,
 * "Developing the MCP server locally". Nothing is created or changed in AWS, and the process is given dummy AWS credentials on purpose.
 *
 *   npm run mcp:dev           start the server and leave it running
 *   npm run mcp:dev:check     start it, run scripts/mcp-local-check.ts against it, stop it (seconds)
 */
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const work = path.join(root, ".mcp-dev");
const port = Number(process.env.PAPYRUS_MCP_DEV_PORT ?? 3001);
const standInPort = Number(process.env.PAPYRUS_MCP_DEV_STANDIN_PORT ?? 4599);
const origin = `https://localhost:${port}`;
const check = process.argv.includes("--check");
const python = process.env.PAPYRUS_PYTHON ?? "python3";
const secret = "local-dev-consent-sealing-secret-0123456789";
fs.mkdirSync(work, { recursive: true });

// A self-signed certificate for localhost: the MCP origin must be HTTPS and the consent cookie is Secure. Trust it once in the browser, or set NODE_EXTRA_CA_CERTS.
const key = path.join(work, "localhost-key.pem");
const cert = path.join(work, "localhost.pem");
if (!fs.existsSync(cert)) {
  const made = spawnSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365", "-keyout", key, "-out", cert, "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"], { stdio: "inherit" });
  if (made.status !== 0) { console.error("openssl could not make the localhost certificate"); process.exit(1); }
}

// The site outputs the routes read: the developer's own (their backend's API and user pool, when amplify_outputs.json exists), with the two MCP entries pointed at the stand-ins.
const sourceOutputs = path.resolve(process.env.PAPYRUS_MCP_DEV_BASE_OUTPUTS ?? path.join(root, "amplify_outputs.json"));
const base = fs.existsSync(sourceOutputs) ? JSON.parse(fs.readFileSync(sourceOutputs, "utf8")) : { version: "1.3" };
const arn = (name) => `arn:aws:lambda:us-east-1:123456789012:function:local-${name}`;
const outputs = { ...base, custom: { ...base.custom, mcpOAuth: { functionArn: arn("mcp-oauth"), origin }, mcpTools: { functionArn: arn("mcp-tools"), appsEnabled: false, allowedOrigins: [] } } };
const outputsPath = path.join(work, "amplify_outputs.json");
fs.writeFileSync(outputsPath, JSON.stringify(outputs, null, 2));

const environment = {
  ...process.env,
  PAPYRUS_AMPLIFY_OUTPUTS: outputsPath,
  PAPYRUS_MCP_OAUTH_CLIENTS: process.env.PAPYRUS_MCP_OAUTH_CLIENTS ?? JSON.stringify({ "mcp-dev": ["http://127.0.0.1:8976/callback", "http://localhost:8976/callback"] }),
  PAPYRUS_PROSPECTUS_SESSION_SECRET_PARAMETER: "/local/mcp-dev/consent-sealing-secret",
  PAPYRUS_SITE_ORIGIN: origin,
  // Every AWS call the routes make goes to the stand-ins, and no real credential is used.
  AWS_ENDPOINT_URL_LAMBDA: `http://127.0.0.1:${standInPort}`, AWS_ENDPOINT_URL_SSM: `http://127.0.0.1:${standInPort}`,
  AWS_ACCESS_KEY_ID: "local", AWS_SECRET_ACCESS_KEY: "local", AWS_REGION: "us-east-1", AWS_DEFAULT_REGION: "us-east-1", AWS_PROFILE: "",
  // The tools stand-in reads the site's own API with the principal's ID token.
  PAPYRUS_GRAPHQL_ENDPOINT: outputs.data?.url ?? "https://127.0.0.1:9/graphql",
  PYTHONPATH: path.join(root, "src"), PYTHONUNBUFFERED: "1",
  NODE_EXTRA_CA_CERTS: cert, NEXT_TELEMETRY_DISABLED: "1",
};
delete environment.AWS_SESSION_TOKEN;

const children = [];
const start = (command, args, label) => {
  const child = spawn(command, args, { cwd: root, env: environment, stdio: ["ignore", "pipe", "pipe"] });
  for (const stream of [child.stdout, child.stderr]) stream.on("data", (data) => String(data).split("\n").filter(Boolean).forEach((line) => console.log(`[${label}] ${line}`)));
  child.on("exit", (code) => { if (!stopping) { console.error(`[${label}] exited with ${code}`); stop(1); } });
  children.push(child);
  return child;
};
let stopping = false;
function stop(code) { stopping = true; for (const child of children) child.kill("SIGTERM"); setTimeout(() => process.exit(code), 300); }
process.on("SIGINT", () => stop(0)); process.on("SIGTERM", () => stop(0));

start(python, [path.join(root, "scripts", "mcp_local_lambdas.py"), String(standInPort), origin, secret], "stand-ins");
start(path.join(root, "node_modules", ".bin", "next"), ["dev", "-p", String(port), "--experimental-https", "--experimental-https-key", key, "--experimental-https-cert", cert], "next");

if (check) {
  // Ready when the MCP endpoint answers (401 without a token is the right answer) over the local certificate.
  const deadline = Date.now() + 180_000;
  const ready = async () => { try { const response = await fetch(`${origin}/.well-known/oauth-protected-resource/api/mcp`); return response.status === 200; } catch { return false; } };
  process.env.NODE_TLS_REJECT_UNAUTHORIZED = "0";   // this process only, to ask for readiness; the check itself trusts the certificate file
  while (!(await ready())) { if (Date.now() > deadline) { console.error("next dev did not become ready"); stop(1); await new Promise(() => {}); } await new Promise((r) => setTimeout(r, 500)); }
  const run = spawnSync(path.join(root, "node_modules", ".bin", "tsx"), ["scripts/mcp-local-check.ts"], { cwd: root, env: { ...environment, PAPYRUS_MCP_DEV_ORIGIN: origin, PAPYRUS_MCP_DEV_STANDIN: `http://127.0.0.1:${standInPort}` }, stdio: "inherit" });
  stop(run.status ?? 1);
} else {
  console.log(`\nMCP endpoint: ${origin}/api/mcp   (trust the certificate in ${cert}, or accept the browser warning once)`);
  console.log(`A scripted check:  npm run mcp:dev:check   (or, against this running server: npx tsx scripts/mcp-local-check.ts)\n`);
}
