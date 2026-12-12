import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { listMcpAppResources, readMcpAppResource, withMcpAppMetadata } from "../lib/mcp/apps";
import * as story from "../lib/mcp/views/story";
import * as reference from "../lib/mcp/views/reference";
import * as queue from "../lib/mcp/views/queue";
import * as preview from "../lib/mcp/views/preview";
import * as upload from "../lib/mcp/views/upload";

const resources = listMcpAppResources();
assert.equal(resources.length, 1);
assert.equal(resources[0].uri, "ui://papyrus/app");
for (const resource of resources) {
  const result = readMcpAppResource(resource.uri);
  assert.equal(result.contents[0].mimeType, "text/html;profile=mcp-app");
  assert.deepEqual(result.contents[0]._meta.ui.csp, { connectDomains: [], resourceDomains: [] });
  assert.equal((result.contents[0]._meta.ui as Record<string, unknown>).preferredDisplayMode, undefined, "every view opens inline; the expand button is the way to the side panel");
  assert.match(result.contents[0].text, /ui\/initialize/);
  assert.match(result.contents[0].text, /textContent/);
  assert.doesNotMatch(result.contents[0].text, /localStorage|Authorization|Bearer/);
  // The app makes exactly one network request: the PUT of a picture to the address the site's upload slot answered with (PPY-c08b0b). No other fetch, no other way out.
  assert.equal(result.contents[0].text.match(/fetch\(/g)?.length, 1);
  assert.match(result.contents[0].text, /fetch\(slot\.uploadUrl,\{method:'PUT',headers:slot\.requiredHeaders,body:state\.file\}\)/);
  assert.doesNotMatch(result.contents[0].text, /XMLHttpRequest|sendBeacon|WebSocket|EventSource|importScripts|<script src|<link |<img |<iframe/);
}
assert.throws(() => readMcpAppResource("ui://unknown"));
assert.throws(() => readMcpAppResource("ui://papyrus/card"), "the old card resource is gone");
assert.throws(() => readMcpAppResource("ui://papyrus/reference"), "the old per-record resources are gone");
assert.throws(() => readMcpAppResource("ui://papyrus/story"));
assert.equal(withMcpAppMetadata({name: "papyrus", inputSchema: {}})._meta?.ui.resourceUri, resources[0].uri);
assert.equal(withMcpAppMetadata({name: "papyrus_write", inputSchema: {}})._meta, undefined);
assert.equal(withMcpAppMetadata({name: "reader_submit", inputSchema: {}})._meta, undefined);
// The app reads through papyrus, writes through papyrus_write with argv, and carries the commands it may use as data.
const html = readMcpAppResource(resources[0].uri).contents[0].text;
assert.match(html, /read = argv => call\('papyrus', argv\)/);
assert.match(html, /write = argv => call\('papyrus_write', argv\)/);
// The markup is a module constant, so the resource needs no file read (a read from the working directory is not bundled with the route).
assert.match(html, /^<!doctype html>/);
assert.match(html, /availableCommands/);
assert.match(html, /available\.has\('references approve'\)/);
assert.doesNotMatch(html, /references_decide|stories_show|set-stars|availableTools|ui:\/\/papyrus\/card/);
// The app declares the display modes it can be drawn in, asks to expand only from a click, and tells the agent after a review is answered.
assert.match(html, /availableDisplayModes:\['inline','fullscreen'\]/);
assert.match(html, /ui\/request-display-mode/);
assert.match(html, /ui\/update-model-context/);
// Every view is registered in the app under the name its module gives, and exports the commands it may send as grammar words.
for (const view of [story, reference, queue, upload, preview]) {
  assert.match(html, new RegExp(`views\\.${view.viewName} = `));
  assert.ok(view.commands.length > 0 && view.commands.every(words => /^[a-z]+( [a-z-]+)*$/.test(words)), view.viewName);
}
// The server offers each view the commands the view exports (src/papyrus_content/mcp_tools.py VIEW_COMMANDS); features_backend/mcp/mcp-views.feature checks the same against the grammar.
const serverSource = readFileSync(new URL("../src/papyrus_content/mcp_tools.py", import.meta.url), "utf8");
const offered = Object.fromEntries([...serverSource.matchAll(/^    "([a-z]+)": \(((?:"[^"]+",? ?)+)\),$/gm)].map(([, name, words]) => [name, [...words.matchAll(/"([^"]+)"/g)].map(word => word[1])]));
for (const view of [story, reference, queue, upload, preview]) assert.deepEqual(offered[view.viewName], [...view.commands], `the server offers the ${view.viewName} view what it exports`);
// The preview draws the site's own layout: its resource lists the site's public origin and the picture preview host to load from, connects nowhere and frames nothing.
const siteOrigin = "https://news.example", pictureHost = "https://bucket.s3.us-east-1.amazonaws.com";
const previewResource = readMcpAppResource(resources[0].uri, { previewDomains: [siteOrigin, pictureHost, siteOrigin] }).contents[0]._meta.ui as Record<string, any>;
assert.deepEqual(previewResource.csp.resourceDomains, [siteOrigin, pictureHost]);
assert.deepEqual(previewResource.csp.connectDomains, []);
assert.equal(previewResource.csp.frameDomains, undefined);
assert.equal(previewResource.preferredDisplayMode, undefined);
assert.deepEqual(listMcpAppResources({ previewDomains: [siteOrigin] })[0]._meta.ui.csp.resourceDomains, [siteOrigin]);
for (const bad of ["*", "http://news.example", "https://news.example/path", "news.example"]) assert.throws(() => readMcpAppResource(resources[0].uri, { previewDomains: [bad] }), /exact HTTPS origins/);
console.log("MCP App resource checks passed");
