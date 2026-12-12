import assert from "node:assert/strict";
import { computedPublicId } from "../lib/story-public-id";
import { parseStoryAddress, storyAddressPath, storyNewsroomPath, storyVersionPath } from "../lib/story-newsroom-address";

// The newsroom address of a Story is its public id alone (Ryan, 2026-12-11): never the slug or the item id, so slug edits break nothing.
const lineage = "content-item-who-should-be-able-to-slow-down-ai-680dc2407a262204";
const id = computedPublicId(lineage);
assert.equal(storyNewsroomPath({ id: `${lineage}-v4`, lineageId: lineage }), `/newsroom/stories/${id}`);
assert.equal(storyNewsroomPath({ id: `${lineage}-v4`, lineageId: lineage, metadata: JSON.stringify({ publicId: "0a0a0a0a" }) }), "/newsroom/stories/0a0a0a0a", "a pinned id wins");
assert.equal(storyVersionPath({ lineageId: lineage }, 3), `/newsroom/stories/${id}/versions/3`);
// A translation shares its group's id (a tenant prefix is not part of the group) and names its language; the primary does not.
assert.equal(storyNewsroomPath({ lineageId: "t", languageGroupId: "acme#primary", language: "es-419" }), `/newsroom/stories/${computedPublicId("primary")}/es-419`);
assert.equal(storyNewsroomPath({ lineageId: "primary", languageGroupId: "acme#primary", language: "en" }), `/newsroom/stories/${computedPublicId("primary")}`);
// The Python twin builds the same paths (src/papyrus_content/console_links_test.py), so CLI and console links agree.

assert.deepEqual(parseStoryAddress(["0a1b2c3d"]), { publicId: "0a1b2c3d", language: null, version: null });
assert.deepEqual(parseStoryAddress(["0a1b2c3d", "versions", "7"]), { publicId: "0a1b2c3d", language: null, version: 7 });
assert.deepEqual(parseStoryAddress(["0a1b2c3d", "es-419"]), { publicId: "0a1b2c3d", language: "es-419", version: null });
assert.deepEqual(parseStoryAddress(["0a1b2c3d", "es-419", "versions", "2"]), { publicId: "0a1b2c3d", language: "es-419", version: 2 });
for (const bad of [["0A1B2C3D"], ["0a1b2c3"], ["my-slug"], ["0a1b2c3d", "my-slug", "extra"], ["0a1b2c3d", "versions"], ["0a1b2c3d", "versions", "0"], ["0a1b2c3d", "versions", "x"]]) {
  assert.equal(parseStoryAddress(bad), null, `not a Story address: ${bad.join("/")}`);
}
assert.equal(storyAddressPath({ publicId: "0a1b2c3d", language: "es-419", version: 4 }), "/newsroom/stories/0a1b2c3d/es-419");
console.log("story newsroom address: ok");
