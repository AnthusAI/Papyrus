/**
 * The thread editor's logic (PPY-151d6e): the edits a person makes to the list of posts, the calls it makes through the doors and the plain sentences it adds. The backend's rules are in
 * features_backend/announcements/announcement-thread-posts.feature; the page is in features/newsroom-thread-editor.feature.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { formatWhen } from "../lib/announcements-model";
import { DEMO_THREAD_DELIVERY, DEMO_X_DELIVERY, createDemoDraftStore } from "../lib/delivery-editor-demo";
import { staleWords } from "../lib/delivery-editor";
import { instantOf } from "../lib/delivery-thread-demo";
import {
  addPostAfter, attachPicture, canMove, canRemove, changeAlt, changeText, costLine, loadThread, movePost, pickerValue, pictureName, pictureUsedBy, postsToWire, previewThread,
  problemsByPost, removePicture, removePost, samePosts, saveThread, scheduleDelivery, type ThreadPreview,
} from "../lib/delivery-thread-editor";

const stale = (named: number, details: Parameters<typeof staleWords>[1]) => staleWords(named, details, formatWhen);
const NOW = Date.parse("2026-12-09T15:00:00Z");

async function opened() {
  const store = createDemoDraftStore(() => NOW);
  return { store, doc: await loadThread(store.read, DEMO_THREAD_DELIVERY) };
}

test("a thread opens as its posts, the Story's illustrations and the version a save must name", async () => {
  const { doc } = await opened();
  assert.deepEqual(doc.posts.map((post) => post.kind), ["lead", "illustration", "illustration", "summary", "link"]);
  assert.equal(doc.version, 1);
  assert.equal(doc.headVersion, 1);
  assert.equal(doc.illustrations.length, 3);
  assert.deepEqual(doc.illustrations.map((entry) => entry.usedByPost), [2, 3, null]);
  assert.equal(doc.link, "https://machines.example/tide-tables");
});

test("a post is added after any card, and after the link post it goes before it", async () => {
  const { doc } = await opened();
  const added = addPostAfter(doc.posts, 0);
  assert.equal(added.posts.length, 6);
  assert.equal(added.posts[1].key, added.key);
  assert.deepEqual([added.posts[1].kind, added.posts[1].text, added.posts[1].picture], ["summary", "", null]);
  const beforeLink = addPostAfter(doc.posts, 4);
  assert.equal(beforeLink.posts[4].key, beforeLink.key);
  assert.equal(beforeLink.posts[5].kind, "link");
});

test("the link post stays last: it is not deleted or moved, and nothing moves past it", async () => {
  const { doc } = await opened();
  assert.equal(canRemove(doc.posts, 4), false);
  assert.equal(canRemove(doc.posts, 3), true);
  assert.equal(canMove(doc.posts, 4, -1), false);
  assert.equal(canMove(doc.posts, 3, 1), false, "the post before the link post cannot go down");
  assert.equal(canMove(doc.posts, 0, -1), false);
  assert.equal(canMove(doc.posts, 1, -1), true);
  assert.deepEqual(removePost(doc.posts, 4), doc.posts, "a refused delete changes nothing");
  assert.equal(removePost(doc.posts, 3).length, 4);
});

test("moving a post swaps it with its neighbour and keeps its picture with it", async () => {
  const { doc } = await opened();
  const moved = movePost(doc.posts, 2, -1);
  assert.equal(moved[1].text, doc.posts[2].text);
  assert.equal(moved[1].picture?.source, doc.posts[2].picture?.source);
  assert.equal(moved[2].text, doc.posts[1].text);
  assert.equal(moved[1].key, doc.posts[2].key, "the card keeps its identity while it moves");
  assert.equal(samePosts(movePost(moved, 1, 1), doc.posts), true);
});

test("a picture comes with its alt text and caption, a summary post that gets one becomes a picture post", async () => {
  const { doc } = await opened();
  const free = doc.illustrations[2];
  assert.equal(pictureUsedBy(doc.posts, free.source), null);
  assert.equal(pictureUsedBy(doc.posts, doc.illustrations[0].source), 2);
  assert.equal(pictureUsedBy(doc.posts, doc.illustrations[0].source, 1), null, "the card being chosen for does not count");
  const attached = attachPicture(doc.posts, 3, free);
  assert.equal(attached[3].kind, "illustration");
  assert.deepEqual(attached[3].picture, { source: free.source, sourceDark: null, alt: free.alt, caption: free.caption });
  const edited = changeAlt(attached, 3, "A map");
  assert.equal(edited[3].picture?.alt, "A map");
  const removed = removePicture(edited, 3);
  assert.deepEqual([removed[3].kind, removed[3].picture], ["summary", null]);
  assert.equal(changeAlt(doc.posts, 0, "No picture here")[0].picture, null, "alt text goes only where there is a picture");
  assert.equal(changeText(doc.posts, 0, "New lead")[0].text, "New lead");
  assert.equal(pictureName("/images/tide-chart.svg?v=2"), "tide-chart.svg");
});

test("the preview follows posts that were never saved: new, moved and with their pictures", async () => {
  const { store, doc } = await opened();
  const added = addPostAfter(movePost(doc.posts, 2, -1), 0).posts;
  const shown = await previewThread(store.read, DEMO_THREAD_DELIVERY, added);
  assert.deepEqual(shown.posts.map((post) => post.label), ["1/6", "2/6", "3/6", "4/6", "5/6", "6/6"]);
  assert.equal(shown.passed, false, "a post with no words fails");
  assert.deepEqual(shown.posts[1].checks.find((check) => check.name === "words")?.problems, ["Post 2 has no words"]);
  assert.equal(shown.posts[2].picture?.alt, doc.posts[2].picture?.alt);
  assert.deepEqual(shown.checks.map((check) => check.name), ["count", "link", "duplicates", "alt"]);
  assert.equal(shown.estimate.total, "0.285");
  assert.equal((await loadThread(store.read, DEMO_THREAD_DELIVERY)).headVersion, 1, "a preview saves nothing");
});

test("the preview says what the whole thread gets wrong: a link before the last post, a picture twice, no alt text", async () => {
  const { store, doc } = await opened();
  let posts = changeText(doc.posts, 1, "Too early https://elsewhere.example/page");
  posts = attachPicture(posts, 2, doc.illustrations[0]);
  posts = changeAlt(posts, 1, "");
  const shown = await previewThread(store.read, DEMO_THREAD_DELIVERY, posts);
  const problem = (name: string) => shown.checks.find((check) => check.name === name)?.problems.join(" ");
  assert.match(problem("link") ?? "", /Post 2 has a link; only the last post carries the Story's link/);
  assert.match(problem("duplicates") ?? "", /is on post 2 and on post 3; a picture is used once/);
  assert.match(problem("alt") ?? "", /The picture of post 2, .*, has no alt text/);
  assert.equal(shown.passed, false);
});

test("the cost is said, and when a price is missing the sentence says which and guesses nothing", () => {
  const base: ThreadPreview = { posts: [], checks: [], rules: null, estimate: { posts: 5, uploads: 2, total: "0.270", missing: [] }, estimateWords: "ignored", passed: true };
  assert.equal(costLine(base), "Estimated cost: $0.270 for 5 posts and 2 picture uploads.");
  const missing: ThreadPreview = { ...base, estimate: { total: null, missing: ["mediaUpload"] }, estimateWords: "The thread cannot be priced: set the mediaUpload price in the announcement settings." };
  assert.equal(costLine(missing), "The thread cannot be priced: set the mediaUpload price in the announcement settings.");
});

test("one save makes one version of the whole thread, and a save that changes nothing says so", async () => {
  const { store, doc } = await opened();
  const posts = changeText(addPostAfter(doc.posts, 0).posts, 1, "The tide is the story.");
  const saved = await saveThread(store.write, DEMO_THREAD_DELIVERY, 1, posts, stale);
  assert.deepEqual(saved, { kind: "saved", version: 2 });
  const after = await loadThread(store.read, DEMO_THREAD_DELIVERY);
  assert.deepEqual([after.headVersion, after.posts.length, after.posts[1].text], [2, 6, "The tide is the story."]);
  assert.deepEqual(await saveThread(store.write, DEMO_THREAD_DELIVERY, 2, after.posts, stale), { kind: "unchanged", version: 2 });
  const older = await loadThread(store.read, DEMO_THREAD_DELIVERY, 1);
  assert.deepEqual([older.version, older.headVersion, older.posts.length], [1, 2, 5], "an older version can be opened to start from");
});

test("a refused save lists every problem on its own and saves nothing", async () => {
  const { store, doc } = await opened();
  let posts = changeText(doc.posts, 1, "Has a link https://elsewhere.example/page");
  posts = changeAlt(posts, 2, "");
  const refused = await saveThread(store.write, DEMO_THREAD_DELIVERY, 1, posts, stale);
  assert.equal(refused.kind, "refused");
  if (refused.kind !== "refused") return;
  assert.ok(refused.problems.some((problem) => problem.startsWith("Post 2 has a link")));
  assert.ok(refused.problems.some((problem) => /post 3, .* has no alt text/.test(problem)));
  assert.match(refused.message, /^Not saved\./);
  assert.equal((await loadThread(store.read, DEMO_THREAD_DELIVERY)).headVersion, 1);
});

test("each problem is set beside the post it names, and one that names none belongs to the whole thread", () => {
  const found = problemsByPost([
    "Post 2 has a link; only the last post carries the Story's link",
    "The picture of post 3, /a.svg, has no alt text",
    "The picture /a.svg is on post 2 and on post 4; a picture is used once",
    "A thread has at least two posts: the lead and the post with the Story's link",
  ]);
  assert.deepEqual([...found.byPost.keys()].sort(), [2, 3, 4]);
  assert.equal(found.byPost.get(2)?.length, 2);
  assert.deepEqual(found.whole, ["A thread has at least two posts: the lead and the post with the Story's link"]);
});

test("a save the thread has moved past is stale and names who saved the newer version; after the lock it is refused", async () => {
  const { store, doc } = await opened();
  store.saveThreadAs(DEMO_THREAD_DELIVERY, "Sierra");
  const late = await saveThread(store.write, DEMO_THREAD_DELIVERY, 1, changeText(doc.posts, 0, "Mine"), stale);
  assert.equal(late.kind, "stale");
  if (late.kind === "stale") assert.match(late.message, /^Not saved\. You were editing version 1, and version 2 was saved by Sierra/);
  store.lock(DEMO_THREAD_DELIVERY);
  const locked = await saveThread(store.write, DEMO_THREAD_DELIVERY, 2, changeText(doc.posts, 0, "Mine"), stale);
  assert.equal(locked.kind, "locked");
  if (locked.kind === "locked") assert.match(locked.message, /explicit unlock/);
});

test("a send time is read in the zone given, then moved, and a crowded time is named in words", async () => {
  const { store } = await opened();
  assert.equal(instantOf("2026-12-14T09:00", "America/New_York")?.toISOString(), "2026-12-14T14:00:00.000Z");
  assert.equal(instantOf("2026-07-14 09:00", "America/New_York")?.toISOString(), "2026-07-14T13:00:00.000Z");
  assert.equal(instantOf("2026-12-14T09:00-05:00", "UTC")?.toISOString(), "2026-12-14T14:00:00.000Z");
  assert.equal(pickerValue("2026-12-14T14:00:00Z", "America/New_York"), "2026-12-14T09:00");
  const clear = await scheduleDelivery(store.write, DEMO_THREAD_DELIVERY, "2026-12-14T09:00", "America/New_York");
  assert.equal(clear.kind, "scheduled");
  if (clear.kind === "scheduled") assert.deepEqual([clear.releaseAt, clear.lockAt, clear.conflicts, clear.minutes], ["2026-12-14T14:00:00Z", "2026-12-14T13:55:00Z", [], 60]);
  const waiting = "2026-12-10T17:00:00Z";   // the demo's waiting post is 26 hours after NOW
  const crowded = await scheduleDelivery(store.write, DEMO_THREAD_DELIVERY, "2026-12-10T12:20", "America/New_York");
  assert.equal(crowded.kind, "scheduled");
  if (crowded.kind === "scheduled") {
    assert.equal(crowded.conflicts.length, 1);
    assert.match(crowded.conflicts[0], new RegExp(`announcement-demo-weekly#x#handle-demo#g1 is due at ${waiting.replace(/[-:]/g, "\\$&")}, 20 minutes from this one; the account asks for 60 minutes between posts\\.`));
    assert.match(crowded.words, /Post spacing: /);
  }
});

test("a time that has passed, no time, and a Delivery that has gone are refused in words", async () => {
  const { store } = await opened();
  const past = await scheduleDelivery(store.write, DEMO_THREAD_DELIVERY, "2026-12-09T09:00", "America/New_York");
  assert.deepEqual(past.kind === "refused" && /^Not scheduled\. 2026-12-09T14:00:00Z is in the past \(it is 2026-12-09T15:00:00Z\); name a time that has not come\.$/.test(past.message), true, JSON.stringify(past));
  assert.deepEqual(await scheduleDelivery(store.write, DEMO_THREAD_DELIVERY, "", "UTC"), { kind: "refused", message: "Pick the date and time it should go out." });
  const gone = await scheduleDelivery(store.write, "announcement-demo-sent#x#handle-demo#g1", "2026-12-20T09:00", "UTC");
  assert.equal(gone.kind === "refused" && /is sent: a Delivery that has gone/.test(gone.message), true, JSON.stringify(gone));
});

test("a single post is no thread: it is refused for the thread reads and its words are saved as before", async () => {
  const store = createDemoDraftStore(() => NOW);
  await assert.rejects(() => loadThread(store.read, DEMO_X_DELIVERY), /is a single post, not a thread/);
  const listing = await store.read("announcements_versions", { delivery: DEMO_X_DELIVERY });
  assert.equal(listing.ok && listing.result.thread, false);
  assert.equal((await store.read("announcements_versions", { delivery: DEMO_THREAD_DELIVERY })).ok, true);
  assert.deepEqual(postsToWire([]), []);
});
