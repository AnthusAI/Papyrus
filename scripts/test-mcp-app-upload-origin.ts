// The MCP App may connect to one host, the site's storage host, so a picture dropped in the view goes straight to its upload slot (PPY-c08b0b).
// Spec: features/mcp/cards.feature ("The App may send a picture to the site's storage host and nowhere else").
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { PutObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
import { mcpToolsOutput, storageUploadOrigin } from "../amplify/mcp-tools/resource";
import { listMcpAppResources, readMcpAppResource } from "../lib/mcp/apps";
import { createSiteMcpHandler, isStorageOrigin, toolsConfigFrom } from "../lib/mcp/server";

const ROOT = path.resolve(__dirname, "..");
const BUCKET = "amplify-site-papyrusmediabucket-abc123";

async function main() {
  // 1. The origin the deploy writes is exactly the origin of the addresses the upload function signs, in any region.
  for (const region of ["us-east-1", "us-west-2", "eu-west-1"]) {
    const s3 = new S3Client({ region, credentials: { accessKeyId: "AKIDEXAMPLE", secretAccessKey: "not-a-secret" } });
    const put = new PutObjectCommand({ Bucket: BUCKET, Key: "newsroom/payloads/item/item-image-file-x-v1/image_candidate_file/abc.png", ContentType: "image/png", ContentLength: 10 });
    const signed = new URL(await getSignedUrl(s3, put, { expiresIn: 600, signableHeaders: new Set(["content-length"]) }));
    assert.equal(signed.origin, storageUploadOrigin(BUCKET, region), `the slot address is on the storage host (${region})`);
    assert.ok(isStorageOrigin(storageUploadOrigin(BUCKET, region)));
  }
  const handler = readFileSync(path.join(ROOT, "amplify/functions/model-attachment-upload/handler.ts"), "utf8");
  assert.match(handler, /const s3 = new S3Client\(\{\}\);/, "the upload function signs with the default (regional, virtual-hosted) S3 address");
  assert.doesNotMatch(handler, /forcePathStyle|endpoint:/, "no custom endpoint: the address stays on the storage host");

  // 2. The deploy writes it beside the tools function, and the backend passes its own bucket.
  const origin = storageUploadOrigin(BUCKET, "us-east-1");
  assert.deepEqual(mcpToolsOutput({ functionArn: "arn:aws:lambda:us-east-1:123456789012:function:tools" }, { PAPYRUS_MCP_APPS: "true" }, origin),
    { functionArn: "arn:aws:lambda:us-east-1:123456789012:function:tools", appsEnabled: true, allowedOrigins: [], uploadOrigin: origin });
  assert.equal("uploadOrigin" in mcpToolsOutput({ functionArn: "arn" }, {}), false);
  assert.match(readFileSync(path.join(ROOT, "amplify/site-backend.ts"), "utf8"),
    /mcpToolsOutput\(mcpTools, process\.env, storageUploadOrigin\(storageBucket\.bucketName, Stack\.of\(storageBucket\)\.region, Stack\.of\(storageBucket\)\.urlSuffix\)[,)]/);

  // 3. The app's description lets the view connect to that one host and load nothing from outside.
  for (const ui of [listMcpAppResources({ uploadOrigin: origin })[0]._meta.ui, readMcpAppResource("ui://papyrus/app", { uploadOrigin: origin }).contents[0]._meta.ui]) {
    assert.deepEqual(ui.csp, { connectDomains: [origin], resourceDomains: [] });
  }
  assert.deepEqual(readMcpAppResource("ui://papyrus/app").contents[0]._meta.ui.csp, { connectDomains: [], resourceDomains: [] }, "no storage host named: nothing to connect to");
  assert.deepEqual(readMcpAppResource("ui://papyrus/app", { uploadOrigin: origin, previewDomains: ["https://news.example", origin] }).contents[0]._meta.ui.csp, { connectDomains: [origin], resourceDomains: ["https://news.example", origin] }, "the upload host to connect to; the site and the preview host to load from");

  // 4. Only an exact HTTPS origin of a bucket's regional address is accepted; anything wider is refused.
  for (const wrong of ["https://*.amazonaws.com", "https://s3.amazonaws.com", `https://${BUCKET}.s3.us-east-1.amazonaws.com/`, `http://${BUCKET}.s3.us-east-1.amazonaws.com`,
    "https://example.com", `https://${BUCKET}.s3.us-east-1.amazonaws.com.evil.example`, `https://user@${BUCKET}.s3.us-east-1.amazonaws.com`]) {
    assert.equal(isStorageOrigin(wrong), false, wrong);
    assert.equal(toolsConfigFrom({ custom: { mcpTools: { functionArn: "arn:aws:lambda:us-east-1:123456789012:function:tools", appsEnabled: true, uploadOrigin: wrong } } }), null,
      `outputs naming ${wrong} are refused, so it is never served`);
  }
  assert.equal(toolsConfigFrom({ custom: { mcpTools: { functionArn: "arn:aws:lambda:us-east-1:123456789012:function:tools", appsEnabled: true, uploadOrigin: origin } } })?.uploadOrigin, origin);

  // 5. The site's MCP server serves the origin from its outputs, to a host that supports Apps.
  const served = createSiteMcpHandler({ oauth: { origin: "https://news.example" } as never, domain: { functionArn: "arn:aws:lambda:us-east-1:123456789012:function:tools", appsEnabled: true, uploadOrigin: origin },
    verify: async () => ({ principal: { kind: "staff", subject: "s", idToken: "t" } }) as never, invoke: async () => ({ tools: [] }) });
  const reply = await served(new Request("https://news.example/api/mcp", { method: "POST", headers: { authorization: "Bearer x", "content-type": "application/json", accept: "application/json, text/event-stream" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "resources/read", params: { uri: "ui://papyrus/app" } }) }));
  const json = await reply.json();
  assert.deepEqual(json.result.contents[0]._meta.ui.csp, { connectDomains: [origin], resourceDomains: [] });
  const listed = await (await served(new Request("https://news.example/api/mcp", { method: "POST", headers: { authorization: "Bearer x", "content-type": "application/json", accept: "application/json, text/event-stream" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 2, method: "resources/list", params: {} }) }))).json();
  assert.deepEqual(listed.result.resources[0]._meta.ui.csp, { connectDomains: [origin], resourceDomains: [] });

  console.log("mcp app upload origin: ok");
}

main().catch((error) => { console.error(error); process.exit(1); });
