import assert from "node:assert/strict";
import { cardCommands, listMcpAppResources, readMcpAppResource, withMcpAppMetadata } from "../lib/mcp/cards";

const resources = listMcpAppResources();
assert.equal(resources.length, 1);
assert.equal(resources[0].uri, "ui://papyrus/card");
for (const resource of resources) {
  const result = readMcpAppResource(resource.uri);
  assert.equal(result.contents[0].mimeType, "text/html;profile=mcp-app");
  assert.deepEqual(result.contents[0]._meta.ui.csp, { connectDomains: [], resourceDomains: [] });
  assert.match(result.contents[0].text, /ui\/initialize/);
  assert.match(result.contents[0].text, /textContent/);
  assert.doesNotMatch(result.contents[0].text, /localStorage|Authorization|Bearer|fetch\(/);
}
assert.throws(() => readMcpAppResource("ui://unknown"));
assert.throws(() => readMcpAppResource("ui://papyrus/reference"), "the old per-record resources are gone");
assert.throws(() => readMcpAppResource("ui://papyrus/story"));
assert.equal(withMcpAppMetadata({name: "papyrus", inputSchema: {}})._meta?.ui.resourceUri, resources[0].uri);
assert.equal(withMcpAppMetadata({name: "papyrus_write", inputSchema: {}})._meta, undefined);
assert.equal(withMcpAppMetadata({name: "reader_submit", inputSchema: {}})._meta, undefined);
assert.deepEqual(cardCommands, [
  "stories show", "stories list-evidence", "stories next-steps", "stories set-rating",
  "references show", "references approve", "references reject", "references set-rating",
  "reviews list", "reviews show", "reviews answer",
]);
// The card reads through papyrus, writes through papyrus_write with argv, and carries the commands it may use as data.
const html = readMcpAppResource(resources[0].uri).contents[0].text;
assert.match(html, /read = argv => call\('papyrus', argv\)/);
assert.match(html, /write = argv => call\('papyrus_write', argv\)/);
assert.match(html, /"references approve"/);
assert.doesNotMatch(html, /references_decide|stories_show|set-stars|availableTools/);
console.log("MCP App resource checks passed");
