/**
 * The draft editor's logic (PPY-9c6b89): the calls it makes, the plain sentences it adds and the demo workspace's answers. The backend's rules are in
 * features_backend/announcements/delivery-editor-door.feature and delivery-channel-preview.feature; the page is in features/newsroom-draft-editor.feature.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { formatWhen } from "../lib/announcements-model";
import { DEMO_EMAIL_DELIVERY, DEMO_X_DELIVERY, createDemoDraftStore, xWeight } from "../lib/delivery-editor-demo";
import { deliveryParts, deliveryTitle, loadDelivery, ownerMark, ownerWords, previewWords, saveWords, staleWords } from "../lib/delivery-editor";

const when = formatWhen;

test("a Delivery's id names its channel and account", () => {
  assert.deepEqual(deliveryParts(DEMO_X_DELIVERY), { channel: "x", account: "handle-demo" });
  assert.equal(deliveryParts("nothing"), null);
  assert.equal(deliveryTitle(DEMO_X_DELIVERY), "X draft, handle-demo");
  assert.equal(deliveryTitle(DEMO_EMAIL_DELIVERY), "Email draft, site-one");
});

test("who saved a version is said in words and a mark together", () => {
  assert.equal(ownerWords({ by: "ellie", owner: "human" }), "Edited by ellie");
  assert.equal(ownerMark({ owner: "human" }), "user-pen");
  assert.equal(ownerWords({ by: "announce", owner: "machine" }), "Drafted by the machine (announce)");
  assert.equal(ownerMark({ owner: "machine" }), "bot");
});

test("a stale save says who saved the newer version and that the words are kept", () => {
  const words = staleWords(1, { head: 2, replacedBy: { number: 2, by: "sierra", at: "2026-12-06T10:00:00Z" } }, when);
  assert.match(words, /^Not saved\. You were editing version 1, and version 2 was saved by sierra, 6 Dec 10:00 UTC while you worked\./);
  assert.match(words, /Your words are still here/);
  assert.match(staleWords(3, {}, when), /a newer version was saved while you worked/);
});

test("X weighs a link as 23 characters whatever its length", () => {
  assert.equal(xWeight("Slow water is on shelves. https://machines.example/slow-water"), 49);
  assert.equal(xWeight("Slow water is on shelves. https://machines.example/a/much/longer/address/than/that"), 49);
});

test("the editor opens a Delivery, previews unsaved words and saves the next version", async () => {
  const store = createDemoDraftStore(() => Date.parse("2026-12-06T12:00:00Z"));
  const opened = await loadDelivery(store.read, DEMO_X_DELIVERY);
  assert.equal(opened.version, 1);
  assert.equal(opened.versions.length, 1);
  assert.equal(opened.text, "Slow water is on shelves. https://machines.example/slow-water");

  const shown = await previewWords(store.read, DEMO_X_DELIVERY, "Slow water, we believe, is on shelves.");
  assert.equal(shown.rendering.kind, "x");
  assert.equal(shown.rendering.weight, 38);
  assert.equal(shown.passed, false);
  assert.deepEqual(shown.checks.map((check) => [check.name, check.passed]), [["length", true], ["rules", false]]);
  assert.deepEqual((await loadDelivery(store.read, DEMO_X_DELIVERY)).versions.length, 1, "previewing saves nothing");

  const saved = await saveWords(store.write, DEMO_X_DELIVERY, 1, "Slow water, said plainly.", when);
  assert.deepEqual(saved, { kind: "saved", version: 2 });
  const after = await loadDelivery(store.read, DEMO_X_DELIVERY);
  assert.equal(after.version, 2);
  assert.equal(after.text, "Slow water, said plainly.");
  assert.deepEqual(after.versions.map((entry) => [entry.number, entry.owner]), [[2, "human"], [1, "machine"]]);

  assert.deepEqual(await saveWords(store.write, DEMO_X_DELIVERY, 2, "Slow water, said plainly.", when), { kind: "unchanged", version: 2 });
});

test("a save of a version the Delivery has moved past is refused, in words, naming who", async () => {
  const store = createDemoDraftStore(() => Date.parse("2026-12-06T12:00:00Z"));
  store.saveAs(DEMO_X_DELIVERY, "sierra", "Sierra's words.");
  const refused = await saveWords(store.write, DEMO_X_DELIVERY, 1, "Ellie's words.", when);
  assert.equal(refused.kind, "stale");
  assert.match((refused as { message: string }).message, /version 2 was saved by sierra/);
  assert.equal((refused as { head: number | null }).head, 2);
  assert.equal((await loadDelivery(store.read, DEMO_X_DELIVERY)).text, "Sierra's words.", "the refused words were not saved");
});

test("any other refusal is the service's own sentence, and a service that does not answer is said plainly", async () => {
  const store = createDemoDraftStore();
  const missing = await saveWords(store.write, "announcement-none#x#nobody#g1", 1, "Words.", when);
  assert.equal(missing.kind, "refused");
  assert.match((missing as { message: string }).message, /^Not saved\. No Delivery/);
  const down = await saveWords(async () => { throw new Error("The announcements service did not answer. Nothing was saved."); }, DEMO_X_DELIVERY, 1, "Words.", when);
  assert.deepEqual(down, { kind: "refused", message: "Not saved. The announcements service did not answer. Nothing was saved." });
  await assert.rejects(() => loadDelivery(store.read, "announcement-none#x#nobody#g1"), /No Delivery/);
});

test("an email draft shows its subject and the line a reader sees first", async () => {
  const store = createDemoDraftStore();
  const shown = await previewWords(store.read, DEMO_EMAIL_DELIVERY, "# [A subject](https://machines.example/a)\n\nThe first paragraph.\n\nThe second.");
  assert.equal(shown.rendering.kind, "email");
  assert.equal(shown.rendering.subject, "A subject");
  assert.equal(shown.rendering.preview, "The first paragraph.");
  assert.deepEqual(shown.checks.map((check) => check.name), ["rules"]);
});

test("the write door's request matches the schema field", () => {
  const client = readFileSync("lib/announcements-write-door-client.ts", "utf8");
  const schema = readFileSync("amplify/functions/image-service/schema.ts", "utf8");
  const field = /announcementsWrite: a[\s\S]*?\.arguments\(\{([^}]*)\}\)/.exec(schema)?.[1] ?? "";
  for (const argument of ["op", "input", "requestId"]) assert.match(field, new RegExp(`${argument}:`), `the schema field takes ${argument}`);
  assert.match(client, /mutation AnnouncementsWrite\(\$op: String!, \$input: AWSJSON, \$requestId: ID!\) \{ announcementsWrite\(op: \$op, input: \$input, requestId: \$requestId\) \}/);
  assert.match(client, /requestId: crypto\.randomUUID\(\)/, "each save carries a request id");
});
