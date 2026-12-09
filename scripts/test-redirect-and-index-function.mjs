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
for (const testCase of golden.cases.filter((entry) => !entry.originRequest)) {   // the id route is not in the viewer function (originRequest cases are for the Python twin)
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
const size = Buffer.byteLength(compile({ negotiateMarkdown: true, directoryTwins: true }, golden.rules));
assert.ok(size < 10 * 1024, `function is ${size} bytes`);

console.log(`redirect-and-index function ok (${golden.cases.length} golden cases, ${size} bytes with every flag on)`);
