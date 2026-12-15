/** Offline coverage of `setItemStars` in the real category-action Lambda, and of the schema rules around it: stars are private and never reach published output. */
import assert from "node:assert/strict";
import * as asyncHooks from "node:async_hooks";
import * as crypto from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { runInNewContext } from "node:vm";
import { build } from "esbuild";
import type { AttributeValue, GetItemCommandInput, TransactWriteItemsCommandInput } from "@aws-sdk/client-dynamodb";
function unmarshall(row: Record<string, AttributeValue>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(row).map(([key, value]) => {
    if (value.M) return [key, unmarshall(value.M)];
    if (value.N !== undefined) return [key, Number(value.N)];
    return [key, value.S ?? null];
  }));
}
import { Kind, parse, valueFromASTUntyped } from "graphql";
import { schema } from "../amplify/data/schema";
import { projectContentItemBoard } from "../lib/newsroom-board";

type Row = Record<string, unknown> & { id: string };
type Event = { info: { fieldName: string }; identity: unknown; arguments: Record<string, unknown> };
const root = resolve(import.meta.dirname, "..");
const clone = <T,>(value: T): T => structuredClone(value);
const STAR_FIELDS = ["starRating", "starRatedAt", "starRatedBy"];

function modelFields(source: string, modelName: string): Set<string> {
  const start = new RegExp(`^  ${modelName}: `, "m").exec(source);
  assert.ok(start, `model ${modelName} found`);
  const rest = source.slice(start.index);
  const end = rest.indexOf(".secondaryIndexes");
  return new Set([...(end === -1 ? rest : rest.slice(0, end)).matchAll(/^\s{6}(\w+): a\./gm)].map((match) => match[1]));
}

async function main() {
  // The schema: only editors and admins may rate; Item has the three fields in both schema files; PublishedItem and the draft-preview type never do.
  const document = parse(schema.transform().schema);
  const mutation = document.definitions.find((definition) => definition.kind === Kind.OBJECT_TYPE_DEFINITION && definition.name.value === "Mutation");
  assert.ok(mutation?.kind === Kind.OBJECT_TYPE_DEFINITION);
  const field = mutation.fields?.find((candidate) => candidate.name.value === "setItemStars");
  assert.ok(field, "setItemStars is in the deployed schema");
  const rules = field.directives?.find((directive) => directive.name.value === "auth")?.arguments?.find((argument) => argument.name.value === "rules");
  assert.ok(rules);
  assert.deepEqual(clone(valueFromASTUntyped(rules.value)), [{ allow: "groups", groups: ["editor", "admin"] }], "only editor and admin groups can rate a Story");
  for (const file of ["amplify/data/schema.ts", "amplify/data/resource.ts"]) {
    const source = readFileSync(resolve(root, file), "utf8");
    for (const name of STAR_FIELDS) {
      assert.ok(modelFields(source, "Item").has(name), `Item.${name} is in ${file}`);
      assert.ok(!modelFields(source, "PublishedItem").has(name), `PublishedItem.${name} must not exist in ${file}: stars are never published`);
    }
    assert.match(source, /setItemStars: a/, `${file} declares the mutation`);
  }
  const repository = readFileSync(resolve(root, "lib/graphql-content-repository.ts"), "utf8");
  const graphqlItem = /type GraphQLItem = \{([\s\S]*?)\n\};/.exec(repository)?.[1] ?? "";
  for (const name of STAR_FIELDS) assert.ok(!graphqlItem.includes(name), `GraphQLItem (what pages are built from) never carries ${name}`);

  // The handler, with an in-memory Item table.
  const rows = new Map<string, Row>();
  const writes: Array<{ model: string; operation: string; input: Row }> = [];
  let conflict = false;
  let versionPageSize = Infinity;
  const history: Record<string, unknown>[] = [];
  const transactions: TransactWriteItemsCommandInput[] = [];
  const receipts = new Map<string, Record<string, AttributeValue>>();
  class Transaction { constructor(readonly input: TransactWriteItemsCommandInput) {} }
  class ReadReceipt { constructor(readonly input: GetItemCommandInput) {} }
  class Database {
    async send(command: Transaction | ReadReceipt) {
      if (command instanceof ReadReceipt) return { Item: receipts.get(command.input.Key!.storyKey.S!) };
      transactions.push(clone(command.input));
      const [change, ...puts] = command.input.TransactItems!;
      const mutation = change.Update ?? change.ConditionCheck!;
      const row = rows.get(mutation.Key!.id.S!)!;
      const values = unmarshall(mutation.ExpressionAttributeValues!);
      const receipt = puts.map(write => write.Put?.Item).find(record => record?.eventKey?.S === "receipt");
      const exists = receipt && receipts.has(receipt.storyKey.S!);
      const stale = conflict || Object.values(mutation.ExpressionAttributeNames!).some(key => {
        return (row[key] ?? null) !== (values[":" + key] ?? null);
      });
      if (stale || exists) throw Object.assign(new Error("write conflict"), { name: "TransactionCanceledException",
        CancellationReasons: command.input.TransactItems!.map((_, index, entries) => ({ Code: (stale && !index) || (exists && index === entries.length - 1) ? "ConditionalCheckFailed" : "None" })) });
      if (change.Update) {
        const input = { id: row.id, starRevision: values[":newRevision"], starRating: values[":newStars"] ?? null,
          starRatedAt: values[":newAt"] ?? null, starRatedBy: values[":newBy"] ?? null };
        for (const key of ["starRevision", "starRating", "starRatedAt", "starRatedBy"]) assert.ok(change.Update.UpdateExpression!.includes("#" + key));
        if (!input.starRating) assert.match(change.Update.UpdateExpression!, /REMOVE #starRating, #starRatedBy, #starRatedAt/);
        Object.assign(row, input);
        writes.push({ model: "Item", operation: "update", input });
      }
      for (const { Put } of puts) {
        assert.equal(Put!.ConditionExpression, "attribute_not_exists(storyKey)");
        if (Put!.Item!.eventKey.S === "receipt") receipts.set(Put!.Item!.storyKey.S!, Put!.Item!);
        else history.push(unmarshall(Put!.Item!));
      }
      return {};
    }
  }
  const client = { models: {
    Item: {
      get: async ({ id }: { id: string }) => ({ data: clone(rows.get(id) ?? null) }),
      // Pages of `versionPageSize` rows, as the store ends a page at its size limit: the token is the offset of the next row.
      listItemsByLineageAndVersion: async ({ lineageId }: { lineageId: string }, options?: { nextToken?: string | null }) => {
        const all = [...rows.values()].filter((row) => row.lineageId === lineageId).map(clone);
        const start = Number(options?.nextToken ?? 0);
        const end = start + versionPageSize;
        return { data: all.slice(start, end), nextToken: end < all.length ? String(end) : null };
      },
      create: async (input: Row) => { writes.push({ model: "Item", operation: "create", input: clone(input) }); return { data: input }; },
      update: async (input: Row) => {
        assert.ok(rows.has(input.id), "update needs an existing Item");
        rows.set(input.id, { ...rows.get(input.id)!, ...clone(input) });
        writes.push({ model: "Item", operation: "update", input: clone(input) });
        return { data: clone(rows.get(input.id)) };
      },
    },
    PublishedItem: {
      get: async () => ({ data: null }),
      update: async (input: Row) => { writes.push({ model: "PublishedItem", operation: "update", input: clone(input) }); return { data: input }; },
      create: async (input: Row) => { writes.push({ model: "PublishedItem", operation: "create", input: clone(input) }); return { data: input }; },
    },
  } };
  // The asynchronous call that asks content-actions to refresh the listings: recorded, never made.
  const invocations: Array<{ functionName: string; type: string; payload: unknown }> = [];
  const environment = { env: {} as Record<string, string> };
  class FakeInvokeCommand { constructor(readonly input: { FunctionName: string; InvocationType: string; Payload: Uint8Array }) {} }
  class FakeLambdaClient {
    async send(command: FakeInvokeCommand) {
      invocations.push({ functionName: command.input.FunctionName, type: command.input.InvocationType, payload: JSON.parse(new TextDecoder().decode(command.input.Payload)) });
      return {};
    }
  }
  const modules: Record<string, unknown> = {
    "@aws-sdk/client-dynamodb": { DynamoDBClient: Database, TransactWriteItemsCommand: Transaction, GetItemCommand: ReadReceipt },
    "@aws-sdk/client-lambda": { LambdaClient: FakeLambdaClient, InvokeCommand: FakeInvokeCommand },
    "node:async_hooks": asyncHooks,
    "node:crypto": crypto,
    "@aws-amplify/backend/function/runtime": { getAmplifyDataClientConfig: async () => ({ resourceConfig: {}, libraryOptions: {} }) },
    "aws-amplify": { Amplify: { configure: () => undefined } },
    "aws-amplify/data": { generateClient: () => client },
    "fixture:model-payloads": { putJsonModelPayload: async () => undefined, putTextModelPayload: async () => undefined, readJsonModelPayload: async () => null },
  };
  const bundle = await build({
    absWorkingDir: root, entryPoints: ["amplify/functions/category-action/handler.ts"], bundle: true, write: false, platform: "node", format: "cjs", logLevel: "silent",
    external: ["@aws-amplify/backend/function/runtime", "aws-amplify", "aws-amplify/data", "@aws-sdk/client-lambda", "@aws-sdk/client-dynamodb"],
    plugins: [{ name: "offline-payload-storage", setup(builder) { builder.onResolve({ filter: /\/shared\/model-payloads$/ }, () => ({ path: "fixture:model-payloads", external: true })); } }],
  });
  const fixtureModule = { exports: {} as { handler?: (event: Event) => Promise<Record<string, unknown>> } };
  runInNewContext(bundle.outputFiles[0].text, {
    module: fixtureModule, exports: fixtureModule.exports, process: environment, console, TextEncoder,
    require: (name: string) => { assert.ok(Object.hasOwn(modules, name), `no unmocked cloud or network dependency: ${name}`); return modules[name]; },
  });
  const handler = fixtureModule.exports.handler!;
  environment.env.PAPYRUS_ITEM_TABLE = "Item";
  environment.env.PAPYRUS_STORY_ACTIVITY_TABLE = "StoryActivity";
  environment.env.CURATION_WEB_CLIENT_ID = "web-fixture-client";
  environment.env.CURATION_MCP_CLIENT_ID = "mcp-fixture-client";
  // A Cognito token always names its app client; the newsroom's web client is the session these checks are about.
  const sessionOf = (client: string) => ({ sub: "fixture-editor", claims: { sub: "fixture-editor", aud: client, token_use: "id", email: "fixture@example.test", "cognito:groups": ["editor"] } });
  const editor = sessionOf("web-fixture-client");
  const person = { actorKind: "person" };
  const ai = { actorKind: "agent", executionMode: "interactive", agentVendor: "Anthropic", agentProduct: "Claude", modelName: "test", modelVersionStatus: "unavailable" };
  const stars = (itemId: string, count: number | null) => handler({ info: { fieldName: "setItemStars" }, identity: editor, arguments: { itemId, stars: count, provenance: person } });

  rows.set("story-v1", { id: "story-v1", lineageId: "story", versionNumber: 1, versionState: "superseded", versionCreatedAt: "2026-11-01T09:00:00Z", type: "article", status: "draft", stage: "review", updatedAt: "2026-11-01T09:00:00Z" });
  rows.set("story-v2", { id: "story-v2", lineageId: "story", versionNumber: 2, versionState: "current", versionCreatedAt: "2026-11-01T10:00:00Z", type: "article", status: "published", stage: "published", updatedAt: "2026-11-01T10:00:00Z", publishedAt: "2026-11-01T10:00:00Z" });
  rows.set("page-v1", { id: "page-v1", lineageId: "page", versionNumber: 1, versionState: "current", type: "page", status: "draft" });

  const agent = (expectedStarRevision: string | null, count = 4) => handler({ info: { fieldName: "agentSetItemStars" }, identity: editor,
    arguments: { provenance: person, itemId: "story-v2", lineageId: "story", stars: count, expectedUpdatedAt: "2026-11-01T10:00:00Z", expectedStarRevision } });
  await assert.rejects(handler({ info: { fieldName: "agentSetItemStars" }, identity: {},
    arguments: { provenance: person, itemId: "story-v2", lineageId: "story", stars: 4, expectedUpdatedAt: "2026-11-01T10:00:00Z" } }), /cannot rate Stories|neither a user pool identity nor an IAM identity/);
  const asClient = (client: string, fieldName: string) => handler({ info: { fieldName }, identity: sessionOf(client), arguments: { provenance: person, itemId: "story-v2", lineageId: "story", stars: 4, expectedUpdatedAt: "2026-11-01T10:00:00Z" } });
  await assert.rejects(asClient("unconfigured-client", "agentSetItemStars"), /cannot rate Stories/, "a token from a client the site does not know cannot rate");
  environment.env.CURATION_CLI_CLIENT_ID = "cli-fixture-client";
  // A CLI session rates as the person it is signed in as, with a note on where it came from and which agent drove it; --agent is that note.
  await asClient("cli-fixture-client", "agentSetItemStars");
  assert.equal(rows.get("story-v2")!.starRatedBy, "fixture@example.test via cli", "a CLI session rates as the person via cli");
  await handler({ info: { fieldName: "agentSetItemStars" }, identity: sessionOf("cli-fixture-client"), arguments: { provenance: ai, itemId: "story-v2", lineageId: "story", stars: 4, expectedUpdatedAt: "2026-11-01T10:00:00Z", expectedStarRevision: String(rows.get("story-v2")!.starRevision), agentLabel: "Claude" } });
  assert.deepEqual(history.at(-1)!.provenance, { ...ai, actorSub: "fixture-editor", onBehalfOfSub: "fixture-editor" });
  assert.equal(rows.get("story-v2")!.starRatedBy, "fixture@example.test via cli (Claude)", "the agent label is recorded after via cli");
  // clear removes the rating through the same conditional write.
  await handler({ info: { fieldName: "agentSetItemStars" }, identity: sessionOf("cli-fixture-client"), arguments: { provenance: person, itemId: "story-v2", lineageId: "story", stars: 0, clear: true, expectedUpdatedAt: "2026-11-01T10:00:00Z", expectedStarRevision: String(rows.get("story-v2")!.starRevision) } });
  assert.deepEqual([rows.get("story-v2")!.starRating, rows.get("story-v2")!.starRatedBy], [null, null], "clear removes the rating, who and when");
  rows.get("story-v2")!.starRevision = null;
  delete environment.env.CURATION_CLI_CLIENT_ID;
  await assert.rejects(asClient("unconfigured-client", "setItemStars"), /not recognized/);
  await agent(null);
  assert.equal(rows.get("story-v2")!.starRatedBy, "fixture@example.test via signed-in", "a signed-in session rates as the person, never as an agent");
  assert.ok(rows.get("story-v2")!.starRevision);
  conflict = true;
  await assert.rejects(agent(String(rows.get("story-v2")!.starRevision), 5), /stale_revision/);
  assert.equal(rows.get("story-v2")!.starRating, 4);
  conflict = false;
  rows.get("story-v2")!.starRating = null;
  rows.get("story-v2")!.starRatedAt = null;
  rows.get("story-v2")!.starRatedBy = null;
  rows.get("story-v2")!.starRevision = null;

  const before = { writes: writes.length, history: history.length, transactions: transactions.length };
  // A Story whose history spans more pages than one: the rating is judged against the true current version, not the first page's.
  for (let number = 1; number <= 30; number += 1) {
    rows.set(`long-v${number}`, { id: `long-v${number}`, lineageId: "long", versionNumber: number, versionState: number === 30 ? "current" : "superseded",
      versionCreatedAt: `2026-11-01T${String(number % 24).padStart(2, "0")}:00:00Z`, type: "article", status: "draft", stage: "review", updatedAt: `2026-11-02T00:00:${String(number).padStart(2, "0")}Z` });
  }
  versionPageSize = 7;
  const longRating = (itemId: string, updatedAt: string, count = 4) => handler({ info: { fieldName: "agentSetItemStars" }, identity: editor,
    arguments: { provenance: person, itemId, lineageId: "long", stars: count, expectedUpdatedAt: updatedAt, expectedStarRevision: null } });
  await longRating("long-v30", "2026-11-02T00:00:30Z");
  assert.equal(rows.get("long-v30")!.starRating, 4, "a Story with 30 versions over several pages accepts a rating with the current revision");
  await assert.rejects(longRating("long-v29", "2026-11-02T00:00:29Z", 5), /stale_revision/, "a genuinely stale version is still refused");
  await assert.rejects(longRating("long-v30", "2026-11-02T00:00:01Z", 5), /stale_revision/, "a stale updatedAt is still refused");
  assert.equal(rows.get("long-v30")!.starRating, 4);
  await stars("long-v1", 5);
  assert.equal(rows.get("long-v30")!.starRating, 5, "setItemStars finds the current version across pages");
  versionPageSize = Infinity;
  for (let number = 1; number <= 30; number += 1) rows.delete(`long-v${number}`);
  writes.length = before.writes;
  history.length = before.history;
  transactions.length = before.transactions;

  const protectedHistory = history.slice();
  writes.length = 0;
  history.length = 0;
  transactions.length = 0;
  await assert.rejects(handler({ info: { fieldName: "setItemStars" }, identity: editor,
    arguments: { itemId: "story-v2", stars: 5, provenance: { ...ai, publicDisplayName: "A different person" } } }), /Unexpected Story provenance field/);
  await assert.rejects(handler({ info: { fieldName: "setItemStars" }, identity: editor,
    arguments: { itemId: "story-v2", stars: 5, provenance: { ...ai, modelVersion: "secret" } } }), /Unexpected Story provenance field/);
  assert.equal(history.length, 0);
  const first = await stars("story-v1", 4);
  assert.deepEqual([first.ok, first.itemId, first.lineageId, first.stars], [true, "story-v2", "story", 4], "the rating goes on the Story's working record, whichever version was named");
  const row = () => rows.get("story-v2")!;
  assert.equal(row().starRating, 4);
  assert.equal(row().starRatedBy, "fixture@example.test via signed-in", "a signed-in session rates as the person; where it came from is a plain note (no CLI client is named here)");
  assert.ok(typeof row().starRatedAt === "string");
  assert.equal(rows.get("story-v1")!.starRating, undefined, "an older version is not rated");
  assert.deepEqual(writes.map((write) => [write.model, write.operation]), [["Item", "update"]], "a plain update of one row: no new version, no published write");
  assert.deepEqual(Object.keys(writes[0].input).sort(), ["id", ...STAR_FIELDS, "starRevision"].sort(), "only the star fields are written, never stage, status, updatedAt or the content");
  assert.equal(row().stage, "published");
  assert.equal(row().status, "published", "rating a published Story does not unpublish it");
  assert.equal(row().updatedAt, "2026-11-01T10:00:00Z", "rating does not reorder the board, which sorts by update time");

  await stars("story-v2", 2);
  assert.equal(row().starRating, 2, "the newest rating wins");
  await stars("story-v2", null);
  assert.deepEqual([row().starRating, row().starRatedAt, row().starRatedBy], [null, null, null], "clearing removes who and when too");
  assert.deepEqual(history.map(entry => [entry.storyKey, entry.visibility, (entry.before as Row).stars, (entry.after as Row).stars]),
    [[JSON.stringify([null, "story"]), "private", null, 4], [JSON.stringify([null, "story"]), "private", 4, 2], [JSON.stringify([null, "story"]), "private", 2, null]]);
  const retry = () => handler({ info: { fieldName: "setItemStars" }, identity: editor,
    arguments: { itemId: "story-v2", stars: 3, operationId: "stable-rating-request", provenance: person } });
  await retry();
  await stars("story-v2", 2);
  await retry();
  assert.equal(row().starRating, 2, "replaying an earlier successful request cannot overwrite a later rating");
  await stars("story-v2", 2);
  assert.equal(history.length, 5, "neither a replay nor a no-op adds an event");
  const ratingTransactions = transactions.slice();
  const beforeForeign = history.length;
  rows.set("foreign", { ...row(), id: "foreign", tenantId: "other" });
  await assert.rejects(stars("foreign", 4), /outside this site/);
  assert.equal(history.length, beforeForeign);
  await assert.rejects(stars("story-v2", 6), /stars must be an integer from 1 to 5/);
  await assert.rejects(stars("story-v2", 0), /stars must be an integer from 1 to 5/);
  await assert.rejects(stars("page-v1", 3), /Only Stories can be rated/, "a system page is not a Story");
  await assert.rejects(stars("missing", 3), /not found/i);
  for (const stage of ["idea", "reporting", "review", "published", "spiked"]) {
    rows.set("staged-v1", { id: "staged-v1", lineageId: "staged", versionNumber: 1, versionState: "current", type: "article", status: stage === "published" ? "published" : "draft", stage });
    assert.equal((await stars("staged-v1", 5)).ok, true, `a Story at the ${stage} stage can be rated`);
    assert.equal(rows.get("staged-v1")!.stage, stage, "rating never moves the Story to another stage");
  }
  assert.ok(writes.every((write) => write.model === "Item" && write.operation === "update"), "every write was a plain update of an Item row");
  // A site that projects its pages is asked once per rating to refresh the listings; a site that does not is not, and the rating still saves.
  assert.deepEqual(invocations, [], "no projection function is configured, so nobody is called");
  environment.env.PAPYRUS_CONTENT_ACTIONS_FUNCTION = "site-content-actions";
  await stars("story-v2", 5);
  await stars("story-v2", null);
  assert.deepEqual(invocations, [
    { functionName: "site-content-actions", type: "Event", payload: { projectionTask: { task: "story-stars", itemId: "story-v2" } } },
    { functionName: "site-content-actions", type: "Event", payload: { projectionTask: { task: "story-stars", itemId: "story-v2" } } },
  ], "one asynchronous call per rating, naming only the Item version: no star value travels");
  await assert.rejects(stars("story-v2", 9), /stars must be/);
  assert.equal(invocations.length, 2, "a refused rating asks for nothing");
  // The board card carries the rating it was read with; a card read from a published-only row has none to show, which is not the same as unrated.
  const base = { lineageId: "s", versionNumber: 1, stage: "review", type: "article", status: "draft", slug: "s" };
  const board = projectContentItemBoard({ contentItemVersions: [{ ...base, id: "rated-v1", lineageId: "rated", starRating: 4 }, { ...base, id: "unrated-v1", lineageId: "unrated", starRating: null }, { ...base, id: "unknown-v1", lineageId: "unknown" }] });
  assert.deepEqual(board.map((issue) => [issue.nativeId, issue.starRating]), [["rated", 4], ["unrated", null], ["unknown", undefined]]);
  environment.env.CURATION_CLI_CLIENT_ID = "cli-fixture-client";
  rows.set("cli-v1", { id: "cli-v1", lineageId: "cli-lineage", versionNumber: 1, versionState: "current", versionCreatedAt: "2026-11-01T09:00:00Z", type: "article", status: "draft", stage: "review", updatedAt: "2026-11-01T09:00:00Z" });
  const cliRated = await handler({ info: { fieldName: "setItemStars" }, identity: sessionOf("cli-fixture-client"), arguments: { provenance: person, itemId: "cli-v1", stars: 4 } });
  assert.equal(cliRated.ok, true, "the CLI federation client rates as the person");
  if (process.env.PAPYRUS_SHOW_RATING_HISTORY === "1") console.log(JSON.stringify({ protectedHistory, history, ratingTransactions }));
  console.log("Story ratings preserve private history, authority, concurrency and retry semantics.");
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
