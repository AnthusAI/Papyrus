/**
 * The Story editor's "X announcement" step (PPY-0459bb): what it shows for each state of the Story's X announcement and the one call that starts the thread. The backend's rules (one
 * announcement for each Story, a thread replacing a single post that has not gone, refused once a post went) are in features_backend/announcements/announcement-story-thread.feature;
 * the page is in features/newsroom-story-x-thread.feature.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import type { AnnouncementEntry, DeliveryLine } from "../lib/announcement-lines";
import { createDemoDraftStore } from "../lib/delivery-editor-demo";
import { addPostAfter, changeText, loadThread, saveThread } from "../lib/delivery-thread-editor";
import { liveXLine, startThread, stepOf } from "../lib/story-x-thread";
import { staleWords } from "../lib/delivery-editor";
import { formatWhen } from "../lib/announcements-model";

const line = (over: Partial<DeliveryLine>): DeliveryLine => ({
  id: "announcement-1#x#handle#g1", announcementId: "announcement-1", channel: "x", accountId: "handle", generation: 1, state: "ready", words: "Ready", mark: "circle-check", attempts: 0, attention: [], ...over,
});
const entry = (...deliveries: DeliveryLine[]): AnnouncementEntry => ({ id: "announcement-1", kind: "story_published", state: "planned", releaseAt: "2026-12-09T14:00:00Z", deliveries });

test("the live X line is the newest generation, and a post a thread replaced is not it", () => {
  const replaced = line({ id: "a#x#h#g1", generation: 1, state: "superseded" });
  const thread = line({ id: "a#x#h#g2", generation: 2, state: "drafted" });
  assert.equal(liveXLine([entry(replaced, thread, line({ channel: "email", id: "a#email#s#g1" }))])?.id, "a#x#h#g2");
  assert.equal(liveXLine([entry(line({ channel: "email" }))]), null);
  assert.equal(liveXLine([]), null);
});

test("the step offers a thread when X has nothing or a single post that has not gone, and says why when it cannot", () => {
  assert.deepEqual(stepOf(null, false), { kind: "none" });
  assert.equal(stepOf(line({ state: "ready" }), false).kind, "single");
  assert.equal(stepOf(line({ state: "drafted" }), true).kind, "thread");
  assert.equal(stepOf(line({ state: "sent" }), false).kind, "announced");
  assert.equal(stepOf(line({ state: "sending" }), true).kind, "announced");
  assert.equal(stepOf(line({ state: "withdrawn" }), false).kind, "withdrawn");
});

test("starting a thread makes a draft with the Story's link post, which the thread editor then fills in and saves", async () => {
  const store = createDemoDraftStore(() => Date.parse("2026-12-09T15:00:00Z"));
  const started = await startThread(store.write, "preview-item-lineage-copywriting-0");
  assert.equal(started.kind, "started");
  if (started.kind !== "started") return;
  assert.match(started.words, /It goes out when the Story publishes/);
  const doc = await loadThread(store.read, started.id);
  assert.deepEqual(doc.posts.map((post) => post.kind), ["link"]);
  const { posts, key } = addPostAfter(doc.posts, 0);
  assert.equal(posts[0].key, key);
  const written = changeText(posts, 0, "Slow water is on shelves.");
  const stale = (named: number, details: Parameters<typeof staleWords>[1]) => staleWords(named, details, formatWhen);
  const saved = await saveThread(store.write, started.id, doc.headVersion, written, stale);
  assert.equal(saved.kind, "saved");
});

test("a second thread for the same Story is refused in the backend's words, and nothing is made", async () => {
  const store = createDemoDraftStore();
  assert.equal((await startThread(store.write, "story-1")).kind, "started");
  const again = await startThread(store.write, "story-1");
  assert.equal(again.kind, "refused");
  if (again.kind === "refused") assert.match(again.message, /already has a thread draft/);
});
