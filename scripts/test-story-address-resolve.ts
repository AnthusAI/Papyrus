/**
 * How a newsroom Story address opens a Story (components/story-address-client.ts, PPY-7800ce, PPY-b6aa31), over a fake GraphQL client: the claim row of
 * the public id names the Story, a language picks its translation, and the newest version opens unless the address names one.
 */
import assert from "node:assert/strict";
import { resolveStoryAddress, StoryAddressNotFound } from "../components/story-address-client";
import type { GraphqlClient } from "../components/story-reporting-trail-client";

type Row = { id: string; lineageId: string; versionNumber: number; versionState: string; languageGroupId?: string; language?: string };

function site(claims: Record<string, { itemLineageId: string; languageGroupId: string }>, items: Row[]) {
  const asked: string[] = [];
  const client: GraphqlClient = {
    async graphql(options: Record<string, unknown>): Promise<never> {
      const query = String(options.query);
      const variables = options.variables as Record<string, unknown>;
      asked.push(query.match(/\{\s*(\w+)\(/)?.[1] ?? query);
      const answer = (data: Record<string, unknown>) => ({ data }) as never;   // the fake answers only the three queries the resolver makes
      if (query.includes("getPublicIdClaim")) return answer({ getPublicIdClaim: claims[String(variables.id)] ?? null });
      if (query.includes("listItemsByLanguageGroupAndLanguage")) {
        const language = (variables.language as { eq: string }).eq;
        return answer({ listItemsByLanguageGroupAndLanguage: { items: items.filter((row) => row.languageGroupId === variables.group && row.language === language) } });
      }
      if (query.includes("listItemsByLineageAndVersion")) {
        const rows = items.filter((row) => row.lineageId === variables.lineageId).sort((left, right) => right.versionNumber - left.versionNumber);
        return answer({ listItemsByLineageAndVersion: { items: rows, nextToken: null } });
      }
      throw new Error(`unexpected query ${query}`);
    },
  };
  return { client, asked };
}

const story = (lineageId: string, versions: number, extra: Partial<Row> = {}): Row[] =>
  Array.from({ length: versions }, (_, index) => ({ id: `${lineageId}-v${index + 1}`, lineageId, versionNumber: index + 1, versionState: index + 1 === versions ? "current" : "superseded", ...extra }));

async function main() {
  // The current-version link opens the newest version, and keeps doing so after a new version is saved.
  const items = story("content-item-old-title-1234", 2);
  const fake = site({ "acme#0a1b2c3d": { itemLineageId: "content-item-old-title-1234", languageGroupId: "content-item-old-title-1234" } }, items);
  const current = await resolveStoryAddress({ publicId: "0a1b2c3d", language: null, version: null }, "acme#0a1b2c3d", "acme", fake.client);
  assert.deepEqual(current, { lineageId: "content-item-old-title-1234", versionId: "content-item-old-title-1234-v2", versionNumber: 2, newestVersionNumber: 2 });
  items.push({ id: "content-item-old-title-1234-v3", lineageId: "content-item-old-title-1234", versionNumber: 3, versionState: "current" });
  const after = await resolveStoryAddress({ publicId: "0a1b2c3d", language: null, version: null }, "acme#0a1b2c3d", "acme", fake.client);
  assert.equal(after.versionId, "content-item-old-title-1234-v3", "the same link opens the newer version once it is saved");
  assert.deepEqual(fake.asked.filter((name) => name.startsWith("list") || name.startsWith("get")).slice(0, 2), ["getPublicIdClaim", "listItemsByLineageAndVersion"], "a claim read, then the lineage index: nothing is scanned");

  // A version link opens that version and knows the newest, so the page can say a newer one exists.
  const pinned = await resolveStoryAddress({ publicId: "0a1b2c3d", language: null, version: 1 }, "acme#0a1b2c3d", "acme", fake.client);
  assert.deepEqual(pinned, { lineageId: "content-item-old-title-1234", versionId: "content-item-old-title-1234-v1", versionNumber: 1, newestVersionNumber: 3 });
  await assert.rejects(resolveStoryAddress({ publicId: "0a1b2c3d", language: null, version: 9 }, "acme#0a1b2c3d", "acme", fake.client),
    (error: unknown) => error instanceof StoryAddressNotFound && /no version 9/.test(error.message));

  // An id nobody claimed is a clear not-found, never another Story.
  await assert.rejects(resolveStoryAddress({ publicId: "ffffffff", language: null, version: null }, "acme#ffffffff", "acme", fake.client),
    (error: unknown) => error instanceof StoryAddressNotFound && /No Story has the id ffffffff/.test(error.message));

  // A translation is found in its group by language (the group key is tenant-prefixed on a shared backend).
  const group = [...story("primary", 1, { languageGroupId: "acme#primary", language: "en" }), ...story("primary-es", 2, { languageGroupId: "acme#primary", language: "es-419" })];
  const translated = site({ "acme#0b0b0b0b": { itemLineageId: "primary", languageGroupId: "primary" } }, group);
  const spanish = await resolveStoryAddress({ publicId: "0b0b0b0b", language: "es-419", version: null }, "acme#0b0b0b0b", "acme", translated.client);
  assert.equal(spanish.versionId, "primary-es-v2");
  await assert.rejects(resolveStoryAddress({ publicId: "0b0b0b0b", language: "fr", version: null }, "acme#0b0b0b0b", "acme", translated.client),
    (error: unknown) => error instanceof StoryAddressNotFound && /no fr translation/.test(error.message));
  console.log("story address resolve: ok");
}

void main().catch((error) => { console.error(error); process.exitCode = 1; });
