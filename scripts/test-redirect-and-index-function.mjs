import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = fs.readFileSync(path.join(here, "../amplify/publication/redirect-and-index.js"), "utf8");
assert.match(source, /^import cf from "cloudfront";/m);
assert.match(source, /^import crypto from "crypto";/m);

function compile(flags = {}, rules = []) {
  let compiled = source;
  for (const [flag, on] of [
    ["PAPYRUS_STORY_ADDRESS_ID", flags.storyAddressId],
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

function loadFunction(redirects, flags = {}, rules = []) {
  const fakeCloudFront = {
    kvs: () => ({
      get: async (key) => {
        if (!(key in redirects)) throw new Error("KeyNotFound");
        return redirects[key];
      },
    }),
  };
  const executable = compile(flags, rules)
    .replace(/^import cf from "cloudfront";\n/m, "")
    .replace(/^import crypto from "crypto";\n/m, "");
  return new Function("cf", "crypto", `${executable}\nreturn { handler, storeKey };`)(fakeCloudFront, crypto);
}

const { handler } = loadFunction({
  "/old-post/": "/articles/new-post/",
  "/legacy": "https://example.org/elsewhere",
  "/zh/posts/%E6%96%87/": "/zh/%E5%8A%A8%E6%80%81/%E6%96%87/",
});
const viewerRequest = (uri) => ({ request: { uri, headers: {} } });

const redirected = await handler(viewerRequest("/old-post/"));
assert.equal(redirected.statusCode, 301);
assert.equal(redirected.headers.location.value, "/articles/new-post/");

const redirectedToUrl = await handler(viewerRequest("/legacy"));
assert.equal(redirectedToUrl.statusCode, 301);
assert.equal(redirectedToUrl.headers.location.value, "https://example.org/elsewhere");

// A redirect keeps the query string, and the encoded address of a Chinese page matches its encoded key.
const withQuery = await handler({ request: { uri: "/zh/posts/%E6%96%87/", headers: {}, querystring: { utm: { value: "x" }, a: { value: "" } } } });
assert.equal(withQuery.statusCode, 301);
assert.equal(withQuery.headers.location.value, "/zh/%E5%8A%A8%E6%80%81/%E6%96%87/?utm=x&a");
const absoluteWithQuery = await handler({ request: { uri: "/legacy", headers: {}, querystring: { q: { value: "1" } } } });
assert.equal(absoluteWithQuery.headers.location.value, "https://example.org/elsewhere");

assert.equal((await handler(viewerRequest("/"))).uri, "/index.html");
assert.equal((await handler(viewerRequest("/articles/a-post/"))).uri, "/articles/a-post/index.html");
assert.equal((await handler(viewerRequest("/articles/a-post"))).uri, "/articles/a-post/index.html");
assert.equal((await handler(viewerRequest("/404"))).uri, "/404.html");
assert.equal((await handler(viewerRequest("/sitemap.xml"))).uri, "/sitemap.xml");
assert.equal((await handler(viewerRequest("/assets/app.css"))).uri, "/assets/app.css");
assert.equal((await handler(viewerRequest("/tags/c.s/"))).uri, "/tags/c.s/index.html");

// The golden cases shared with the Python twin (src/papyrus_content/edge_routes.py, run by edge_routes_test.py).
const golden = JSON.parse(fs.readFileSync(path.join(here, "../features_backend/fixtures/edge-routes-golden.json"), "utf8"));
const { storeKey } = loadFunction({});
for (const [longPath, hashed] of Object.entries(golden.hashes)) {
  assert.equal(storeKey(longPath), hashed, `hash of ${longPath.slice(0, 20)}`);
}
assert.equal(storeKey("/articles/short/"), "/articles/short/");
assert.equal(storeKey("/" + "x".repeat(511)), "/" + "x".repeat(511));
assert.equal(storeKey("/" + "x".repeat(512)).slice(0, 2), "h:");
for (const testCase of golden.cases) {
  const store = Object.fromEntries(Object.entries(testCase.store).map(([key, target]) => [storeKey(key), target]));
  const { handler: caseHandler } = loadFunction(store, testCase.flags, golden.rules);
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
const size = Buffer.byteLength(compile({ storyAddressId: true, negotiateMarkdown: true, directoryTwins: true }, golden.rules));
assert.ok(size < 10 * 1024, `function is ${size} bytes`);

console.log(`redirect-and-index function ok (${golden.cases.length} golden cases, ${size} bytes with every flag on)`);
