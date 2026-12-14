import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = fs.readFileSync(path.join(here, "../amplify/publication/redirect-and-index.js"), "utf8");
// The edge function keeps no redirect store: no KeyValueStore import, no store lookup, no hashing.
assert.doesNotMatch(source, /cloudfront|kvs|KeyValueStore|storeKey|crypto/i);

function compile(flags = {}, rules = []) {
  let compiled = source;
  for (const [flag, on] of [
    ["PAPYRUS_NEGOTIATE_MARKDOWN", flags.negotiateMarkdown],
    ["PAPYRUS_DIRECTORY_TWINS", flags.directoryTwins],
    ["PAPYRUS_STORY_ADDRESS_ID", flags.storyAddressId],
  ]) {
    if (on) compiled = compiled.replace(`/*${flag}*/false/*END_${flag}*/`, `/*${flag}*/true/*END_${flag}*/`);
  }
  if (rules.length > 0) {
    compiled = compiled.replace("/*PAPYRUS_PATTERN_RULES*/[]/*END_PAPYRUS_PATTERN_RULES*/", `/*PAPYRUS_PATTERN_RULES*/${JSON.stringify(rules)}/*END_PAPYRUS_PATTERN_RULES*/`);
  }
  return compiled;
}

function loadFunction(flags = {}, rules = []) {
  return new Function(`${compile(flags, rules)}\nreturn { handler };`)();
}

const { handler } = loadFunction();
const viewerRequest = (uri) => ({ request: { uri, headers: {} } });

// No redirect store: an address that once redirected is only a path now, and the object store answers not found.
for (const uri of ["/old-post/", "/legacy"]) {
  const response = await handler(viewerRequest(uri));
  assert.equal(response.statusCode, undefined, uri);
}

assert.equal(handler(viewerRequest("/")).uri, "/index.html");
assert.equal(handler(viewerRequest("/articles/a-post/")).uri, "/articles/a-post/index.html");
assert.equal(handler(viewerRequest("/articles/a-post")).uri, "/articles/a-post/index.html");
assert.equal(handler(viewerRequest("/404")).uri, "/404.html");
assert.equal(handler(viewerRequest("/sitemap.xml")).uri, "/sitemap.xml");
assert.equal(handler(viewerRequest("/assets/app.css")).uri, "/assets/app.css");
assert.equal(handler(viewerRequest("/tags/c.s/")).uri, "/tags/c.s/index.html");

// The golden cases shared with the Python twin (src/papyrus_content/edge_routes.py, run by edge_routes_test.py).
const golden = JSON.parse(fs.readFileSync(path.join(here, "../features_backend/fixtures/edge-routes-golden.json"), "utf8"));
for (const testCase of golden.cases) {
  const { handler: caseHandler } = loadFunction(testCase.flags, golden.rules);
  const headers = testCase.accept ? { accept: { value: testCase.accept } } : {};
  const response = await caseHandler({ request: { uri: testCase.uri, headers, querystring: {} } });
  if (testCase.expect.redirect) {
    assert.equal(response.statusCode, testCase.expect.redirect.status, testCase.name);
    assert.equal(response.headers.location.value, testCase.expect.redirect.location, testCase.name);
  } else {
    assert.equal(response.statusCode, undefined, testCase.name);
    assert.equal(response.uri, testCase.expect.uri, testCase.name);
  }
}

// The compiled function, every flag on, stays under the CloudFront Functions limit (10 KB).
const size = Buffer.byteLength(compile({ negotiateMarkdown: true, directoryTwins: true, storyAddressId: true }, golden.rules));
assert.ok(size < 10 * 1024, `function is ${size} bytes`);

console.log(`redirect-and-index function ok (${golden.cases.length} golden cases, ${size} bytes with every flag on)`);

// The hand-run Anth.us edge template carries the same function: with its spliced flags and rules taken out, its code is the
// source's byte for byte, and with the id route on it answers every golden case the way the site backend's function does.
{
  const template = fs.readFileSync(path.join(here, "../infra/edge/anth-us-s3.yaml"), "utf8").split("\n");
  const start = template.findIndex((line) => line.includes("FunctionCode: |"));
  assert.ok(start >= 0);
  const body = [];
  for (let index = start + 1; index < template.length; index += 1) {
    const line = template[index];
    if (line.trim() !== "" && !line.startsWith("        ")) break;
    body.push(line.startsWith("        ") ? line.substring(8) : line);
  }
  const templateCode = body.join("\n").trim() + "\n";
  const stripped = (code) =>
    code
      .replace(/\/\*(PAPYRUS_[A-Z_]+)\*\/.*?\/\*END_\1\*\//g, "/*$1*//*END_$1*/")
      .trim();
  assert.equal(stripped(templateCode), stripped(source), "the Anth.us edge template's function differs from redirect-and-index.js");
  const flagOf = (flag) => new RegExp(`/\\*${flag}\\*/(true|false)/\\*END_${flag}\\*/`).exec(templateCode)[1] === "true";
  assert.equal(flagOf("PAPYRUS_STORY_ADDRESS_ID"), true, "the Anth.us edge template turns the id route on");
  const templateRules = JSON.parse(/\/\*PAPYRUS_PATTERN_RULES\*\/(.*)\/\*END_PAPYRUS_PATTERN_RULES\*\//.exec(templateCode)[1]);
  assert.ok(templateRules.length > 0);
  const fromTemplate = new Function(`${templateCode}\nreturn handler;`)();
  const flags = { negotiateMarkdown: flagOf("PAPYRUS_NEGOTIATE_MARKDOWN"), directoryTwins: flagOf("PAPYRUS_DIRECTORY_TWINS"), storyAddressId: true };
  const { handler: fromSource } = loadFunction(flags, templateRules);
  const uris = [
    "/articles/8bed0bd4/pi-oh-my-pi-and-pi-durable/", "/articles/8bed0bd4/pi-oh-my-pi-and-pi-durable/index.html", "/articles/8bed0bd4/pi-oh-my-pi-and-pi-durable/index.md",
    "/articles/8bed0bd4/anything.md", "/articles/8bed0bd4/", "/articles/8bed0bd4", "/es/articulos/8bed0bd4/x/", "/articles/page/2/",
    "/blog/some-post/", "/blog/page/3/", "/about/", "/about", "/", "/404", "/articles/12345678x/slug/", "/articles/plain-slug/", "/assets/app.css",
  ];
  for (const uri of uris) {
    const a = await fromTemplate({ request: { uri, headers: {}, querystring: {} } });
    const b = await fromSource({ request: { uri, headers: {}, querystring: {} } });
    assert.deepEqual(a, b, `template and function differ for ${uri}`);
  }
  assert.equal((await fromTemplate({ request: { uri: "/articles/8bed0bd4/a-slug/", headers: {}, querystring: {} } })).uri, "/articles/8bed0bd4/index.html");
  assert.equal((await fromTemplate({ request: { uri: "/blog/x/", headers: {}, querystring: {} } })).statusCode, 301);
}
