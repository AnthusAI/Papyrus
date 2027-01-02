import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { storyPublicId, type PublicIdRow } from "../lib/story-public-id";

type Case = { name: string; row: PublicIdRow; tenantId?: string; id?: string; error?: string };
const { cases } = JSON.parse(readFileSync(new URL("./fixtures/story-public-id-cases.json", import.meta.url), "utf8")) as { cases: Case[] };

for (const found of cases) {
  if (found.error) {
    assert.throws(() => storyPublicId(found.row, found.tenantId), new RegExp(found.error), found.name);
  } else {
    assert.equal(storyPublicId(found.row, found.tenantId), found.id, found.name);
  }
}
console.log(`story public id: ${cases.length} cases`);
