import type { AnnouncementsDoor } from "./announcement-lines";
import type { AnnouncementsWriteDoor } from "./announcements-write-door-client";
import {
  DEMO_ILLUSTRATIONS, DEMO_LOCK_LEAD_MINUTES, DEMO_SENT_THREAD_DELIVERY, DEMO_SPACING_MINUTES, DEMO_THREAD_DELIVERY, DEMO_THREAD_LINK, demoThreadPosts, instantOf, isoSeconds, refusals, spacingConflicts,
  threadPreview, threadWords, type DemoPost,
} from "./delivery-thread-demo";
import type { DoorAnswer, IssueDoor, LeftOut } from "./issue-story";
import { LINK, X_LIMIT, xWeight } from "./x-weight";

export { DEMO_SENT_THREAD_DELIVERY, DEMO_THREAD_DELIVERY, xWeight };

/**
 * The draft editor's seeded Deliveries for `?demo=1` and the local preview: the Deliveries of `lib/announcements-demo.ts`, with words, kept in memory. Nothing is sent or stored anywhere.
 * The answers have the shapes the backend gives (`channel_preview.py`, `delivery_versions.py`): X weighs a link as 23 characters against 280, email shows the subject and the line a reader
 * sees first, a save names the version it replaces and a stale one is refused with the version that replaced it. One rule file is seeded (a word to avoid, at error severity) and one that
 * needs judgement, so the checks show both. X stays off: nothing here could be posted.
 */
export const DEMO_X_DELIVERY = "announcement-demo-stuck#x#handle-demo#g1";
export const DEMO_EMAIL_DELIVERY = "announcement-demo-roundup#email#site-one#g1";

const AVOID = "we believe";

type Entry = { number: number; by: string; owner: "human" | "machine"; at: string; replaces: number | null; text: string; posts?: DemoPost[] };
/** Where a Delivery is and when it goes out: what the editor's schedule control reads and moves. */
type Meta = { state: string; releaseAt: string | null; lockAt: string | null; lockedVersion: number | null };

const failure = (op: string, code: string, message: string, details: Record<string, unknown> = {}) => ({ ok: false as const, op, error: { code, message, retryable: false, details } });

function render(channel: string, text: string) {
  if (channel === "x") {
    const weight = xWeight(text);
    const over = Math.max(0, weight - X_LIMIT);
    const links = text.match(LINK) ?? [];
    return { kind: "x", weight, limit: X_LIMIT, over, card: links.length ? links[links.length - 1] : null, lines: text.split("\n"), words: `${weight} of ${X_LIMIT}${over ? `, ${over} over` : ""}` };
  }
  if (channel === "email") {
    const blocks = text.trim().split(/\n\s*\n/).map((block) => block.trim()).filter(Boolean);
    const heading = blocks[0]?.match(/^#+\s*\[(.*)\]\(([^)]+)\)\s*$/);
    const subject = heading ? heading[1] : (blocks[0] ?? "").split("\n")[0].replace(/^#+\s*/, "");
    const preview = (heading ? blocks[1] : blocks[1] ?? "")?.replace(/\s+/g, " ") ?? "";
    return { kind: "email", subject, preview, url: heading ? heading[2] : null, lines: text.split("\n"), words: `Subject: ${subject}${preview ? `. Preview: ${preview}` : ""}` };
  }
  return { kind: "plain", lines: text.split("\n"), words: "This channel has no preview of its own: the words are shown with their line breaks." };
}

function preview(id: string, channel: string, text: string, version: number, saved: boolean) {
  const rendering = render(channel, text);
  const checks: { name: string; passed: boolean; problems: string[] }[] = [];
  if (channel === "x") {
    const over = (rendering as { over: number }).over;
    checks.push({ name: "length", passed: over === 0, problems: over ? [`Too long for X by ${over} characters`] : [] });
  }
  const found = text.toLowerCase().includes(AVOID);
  const findings = found ? [{ guideline: "plain-claims", severity: "error", message: `Avoid "${AVOID}".` }] : [];
  checks.push({ name: "rules", passed: !found, problems: findings.map((finding) => `${finding.guideline}: ${finding.message}`) });
  return {
    id, channel, version, saved, rendering, checks, passed: checks.every((check) => check.passed), guidelines: [],
    rules: {
      applied: [{ name: "plain-claims", severity: "error", scope: "publication" }, { name: "tone-judgement", severity: "warn", scope: "publication" }],
      findings, notChecked: [{ guideline: "tone-judgement", reason: "needs judgement" }],
    },
  };
}

const LEFT_OUT: LeftOut[] = [
  { story: "harbor-pilot", title: "The harbor pilot who retired twice", kind: "excluded", reason: "We ran one like it last week", by: "ellie", at: "2026-12-21T19:05:00Z" },
  { story: "harbor-review-again", title: "Harbor safety, a second look", kind: "duplicate", reason: "a duplicate of The harbor safety review, which is in the issue" },
  { story: "tide-gauge", title: "A tide gauge learns to forecast", kind: "already_sent", reason: "already sent in an earlier issue" },
  { story: "quiet-buoy", title: "The quiet buoy", kind: "below_floor", reason: "under the three-star floor" },
  { story: "old-pier", title: "What the old pier was for", kind: "retired", reason: "the Story was retired" },
];

export type DemoDraftStore = {
  /** The issue of the seeded email Delivery: what it left out, and a Restore that writes the entry back as the next version. Any other Delivery is no issue. */
  issue(delivery: string): Pick<IssueDoor, "read" | "restore">;
  read: AnnouncementsDoor;
  write: AnnouncementsWriteDoor;
  /** Another editor saves the next version: what a stale save is refused for. The demo's stand-in for a second person at work. */
  saveAs(delivery: string, by: string, text: string): number;
  /** The same for a thread: another editor saves the next version of its posts (the posts as they are now, with the lead reworded when none are given). */
  saveThreadAs(delivery: string, by: string, posts?: DemoPost[]): number;
  /** The Delivery locks for sending at its newest version: a late edit needs an explicit unlock by a person. */
  lock(delivery: string): void;
};

export function createDemoDraftStore(now: () => number = Date.now): DemoDraftStore {
  const stamp = (hours: number) => new Date(now() + hours * 3_600_000).toISOString().replace(/\.\d{3}Z$/, "Z");
  const threadRelease = new Date(now() + 24 * 3_600_000);
  const lockBefore = (release: Date) => isoSeconds(new Date(release.getTime() - DEMO_LOCK_LEAD_MINUTES * 60_000));
  const firstThread = demoThreadPosts();
  const deliveries = new Map<string, Entry[]>([
    [DEMO_X_DELIVERY, [{ number: 1, by: "announce", owner: "machine", at: stamp(-3), replaces: null, text: "Slow water is on shelves. https://machines.example/slow-water" }]],
    [DEMO_EMAIL_DELIVERY, [{ number: 1, by: "announce", owner: "machine", at: stamp(-2), replaces: null,
      text: "# [This week on Machines](https://machines.example/weekly)\n\nTwo Stories this week: the harbor safety review and the lighthouse keepers' archive.\n\nRead both on the site." }]],
    [DEMO_THREAD_DELIVERY, [{ number: 1, by: "announce", owner: "machine", at: stamp(-1), replaces: null, text: threadWords(firstThread), posts: firstThread }]],
    [DEMO_SENT_THREAD_DELIVERY, [{ number: 1, by: "announce", owner: "machine", at: stamp(-30), replaces: null, text: threadWords(firstThread), posts: firstThread }]],
  ]);
  const meta = new Map<string, Meta>([
    [DEMO_X_DELIVERY, { state: "ready", releaseAt: stamp(-3), lockAt: stamp(-3), lockedVersion: null }],
    [DEMO_EMAIL_DELIVERY, { state: "drafted", releaseAt: stamp(20), lockAt: stamp(20), lockedVersion: null }],
    [DEMO_THREAD_DELIVERY, { state: "ready", releaseAt: isoSeconds(threadRelease), lockAt: lockBefore(threadRelease), lockedVersion: null }],
    [DEMO_SENT_THREAD_DELIVERY, { state: "sent", releaseAt: stamp(-30), lockAt: stamp(-30), lockedVersion: null }],
  ]);
  const waitingAt = new Date(now() + 26 * 3_600_000);
  const channelOf = (id: string) => id.split("#")[1] ?? "";
  const missing = (op: string, id: string) => failure(op, "not_found", `No Delivery ${JSON.stringify(id)} on this site.`);
  const base = { publication: "demo", warnings: [] as { code: string; message: string }[] };
  const headOf = (id: string): Entry | undefined => (deliveries.get(id) ?? []).slice(-1)[0];

  const save = (id: string, by: string, owner: "human" | "machine", replaces: number, text: string, posts?: DemoPost[]): Entry => {
    const entries = deliveries.get(id) ?? [];
    const entry: Entry = { number: replaces + 1, by, owner, at: stamp(0), replaces, text, ...(posts ? { posts } : {}) };
    deliveries.set(id, [...entries, entry]);
    return entry;
  };

  /** A save names the version it replaces: one the Delivery has moved past is refused with the version that replaced it, one after the lock is refused as locked. */
  const refuseSave = (op: string, id: string, replaces: number | undefined, entries: Entry[]) => {
    const head = entries[entries.length - 1];
    if (replaces === undefined) return failure(op, "invalid_input", "A save names the version it replaces (replaces): read the versions first.", { path: "replaces" });
    if (replaces !== head.number) {
      const replacing = entries.find((entry) => entry.number === replaces + 1) ?? head;
      return failure(op, "stale_version", `${id} is at version ${head.number}: version ${replacing.number}, saved by ${replacing.by} at ${replacing.at}, replaced version ${replaces}, the one you read.`,
        { head: head.number, replacedBy: { number: replacing.number, by: replacing.by, at: replacing.at } });
    }
    const where = meta.get(id);
    if (where?.lockedVersion) return failure(op, "locked", `${id} was locked at ${where.lockAt} with version ${where.lockedVersion} for sending; a late edit needs an explicit unlock by a person first.`);
    return null;
  };

  const threadOf = (id: string): DemoPost[] | null => headOf(id)?.posts ?? null;
  const postsOf = (raw: unknown): DemoPost[] => (Array.isArray(raw) ? raw : []).map((entry) => {
    const post = entry as { text?: unknown; kind?: unknown; picture?: { source?: unknown; sourceDark?: unknown; alt?: unknown; caption?: unknown } | null };
    return {
      text: typeof post.text === "string" ? post.text.trim() : "", kind: typeof post.kind === "string" ? post.kind : "",
      picture: post.picture ? { source: String(post.picture.source ?? ""), sourceDark: post.picture.sourceDark ? String(post.picture.sourceDark) : null, alt: String(post.picture.alt ?? "").trim(), caption: String(post.picture.caption ?? "").trim() } : null,
    };
  });
  const linkOf = (posts: DemoPost[]): string | null => {
    const found = posts.length ? posts[posts.length - 1].text.match(LINK) : null;
    return found ? found[found.length - 1] : null;
  };

  const read = (async (op: string, input: { delivery?: string; version?: number; text?: string; posts?: unknown }) => {
    const id = String(input.delivery ?? "");
    const entries = deliveries.get(id);
    if (op === "announcements_versions") {
      if (!entries) return missing(op, id);
      const head = entries[entries.length - 1]?.number ?? 0;
      const where = meta.get(id);
      const listing = {
        id, version: head, approvedVersion: null, lockedVersion: where?.lockedVersion ?? null, lockedAt: where?.lockedVersion ? where.lockAt : null, preferredVersion: null, candidates: [],
        channel: channelOf(id), state: where?.state ?? null, releaseAt: where?.releaseAt ?? null, lockAt: where?.lockAt ?? null, thread: Boolean(threadOf(id)),
        versions: entries.map((entry) => ({ number: entry.number, by: entry.by, owner: entry.owner, at: entry.at, replaces: entry.replaces, preferred: false, carried: false, blocks: entry.text.split(/\n\s*\n/).map(() => ({ owner: entry.owner, pinned: entry.owner === "human" })) })),
      };
      if (input.version !== undefined) {
        const found = entries.find((entry) => entry.number === input.version);
        if (!found) return failure(op, "not_found", `${id} has no version ${input.version}.`);
        return { ok: true as const, op, ...base, result: { ...listing, text: found.text } };
      }
      return { ok: true as const, op, ...base, result: listing };
    }
    if (op === "announcements_thread_show") {
      if (!entries) return missing(op, id);
      const head = entries[entries.length - 1];
      const found = input.version !== undefined ? entries.find((entry) => entry.number === input.version) : head;
      if (!found) return failure(op, "not_found", `${id} has no version ${input.version}.`);
      if (!found.posts) return failure(op, "constraint_conflict", `${id} is a single post, not a thread: its words are saved with save-draft.`);
      const used = new Map(found.posts.flatMap((post, index) => (post.picture ? [[post.picture.source, index + 1] as const] : [])));
      return { ok: true as const, op, ...base, result: {
        id, version: found.number, headVersion: head.number, link: linkOf(found.posts), posts: found.posts.map((post) => ({ ...post, picture: post.picture ? { ...post.picture } : null })),
        illustrations: DEMO_ILLUSTRATIONS.map((entry) => ({ ...entry, usedByPost: used.get(entry.source) ?? null })), yaml: "",
      } };
    }
    if (op === "announcements_preview") {
      if (!entries) return missing(op, id);
      const head = entries[entries.length - 1];
      if (input.posts !== undefined) {
        if (!head.posts) return failure(op, "invalid_input", `${id} is a single post, not a thread: preview its words with text.`, { path: "posts" });
        const posts = postsOf(input.posts);
        const text = threadWords(posts);
        if (!text.replace(/---/g, "").trim()) return failure(op, "invalid_input", "There are no words to show yet: give the words (text) or name a version that has some.", { path: "text" });
        const answer = preview(id, "x", text, head.number, false);
        const shown = threadPreview(posts, linkOf(posts) ?? DEMO_THREAD_LINK);
        const rules = answer.checks.filter((check) => check.name === "rules");
        return { ok: true as const, op, ...base, result: { ...answer, checks: rules, thread: shown, passed: answer.passed && shown.passed } };
      }
      const given = input.text !== undefined;
      const text = given ? input.text! : (input.version !== undefined ? entries.find((entry) => entry.number === input.version)?.text : head?.text) ?? "";
      if (!text.trim()) return failure(op, "invalid_input", "There are no words to show yet: give the words (text) or name a version that has some.", { path: "text" });
      return { ok: true as const, op, ...base, result: preview(id, channelOf(id), text, input.version ?? head?.number ?? 0, !given) };
    }
    return failure(op, "unknown_operation", `The demo has no ${op}.`);
  }) as unknown as AnnouncementsDoor;

  const writeThread = (op: string, input: { delivery: string; replaces?: number; posts?: unknown }) => {
    const entries = deliveries.get(input.delivery)!;
    const head = entries[entries.length - 1];
    if (!head.posts) return failure(op, "constraint_conflict", `${input.delivery} is a single post, not a thread: its words are saved with save-draft.`);
    const refused = refuseSave(op, input.delivery, input.replaces, entries);
    if (refused) return refused;
    const posts = postsOf(input.posts);
    const problems = refusals(posts, linkOf(head.posts));
    if (problems.length) return failure(op, "constraint_conflict", `The thread was not saved: ${problems.join("; ")}. Nothing was saved.`, { problems });
    const words = threadWords(posts);
    if (words === head.text && JSON.stringify(posts) === JSON.stringify(head.posts)) return { ok: true as const, op, ...base, result: { id: input.delivery, status: "unchanged", version: head.number, replaces: null, blocks: [] } };
    const saved = save(input.delivery, "Preview editor", "human", head.number, words, posts);
    return { ok: true as const, op, ...base, result: { id: input.delivery, status: "saved", version: saved.number, replaces: head.number, blocks: [{ owner: "human", pinned: true }] } };
  };

  const schedule = (op: string, input: { delivery: string; at?: string; zone?: string }) => {
    const where = meta.get(input.delivery)!;
    const moment = instantOf(String(input.at ?? ""), input.zone ?? "");
    if (!String(input.at ?? "").trim() || !moment) return failure(op, "invalid_input", `${JSON.stringify(input.at ?? "")} is not a time. Use 2026-11-13 09:00 (the publication's time zone) or 2026-11-13T14:00:00Z.`, { path: "at" });
    const current = new Date(now());
    if (moment.getTime() <= current.getTime()) return failure(op, "constraint_conflict", `${isoSeconds(moment)} is in the past (it is ${isoSeconds(current)}); name a time that has not come.`);
    if (!["drafted", "ready", "blocked"].includes(where.state)) return failure(op, "constraint_conflict", `${input.delivery} is ${where.state}: a Delivery that has gone, is going out or was stopped is not scheduled again.`);
    const conflicts = channelOf(input.delivery) === "x" ? spacingConflicts(moment, waitingAt) : [];
    const previous = where.releaseAt;
    where.releaseAt = isoSeconds(moment);
    where.lockAt = lockBefore(moment);
    const words = `${input.delivery} will go out at ${where.releaseAt}${previous ? ` (it was ${previous})` : ""}.${conflicts.length ? ` Post spacing: ${conflicts.join(" ")}` : ` It is at least ${DEMO_SPACING_MINUTES} minutes from every other post of the account.`}`;
    return { ok: true as const, op, ...base, result: { id: input.delivery, releaseAt: where.releaseAt, lockAt: where.lockAt, previousReleaseAt: previous, lockedVersion: where.lockedVersion, spacing: { minutes: DEMO_SPACING_MINUTES, conflicts }, words } };
  };

  /** A person writes the Story's thread before it publishes (`announcements_thread_start`): a draft with only the link post, one for each Story, which the thread editor then fills in. */
  const startedFor = new Map<string, string>();
  const startThread = (op: string, input: { story?: string }) => {
    const story = String(input.story ?? "");
    const existing = startedFor.get(story);
    if (existing) return failure(op, "constraint_conflict", `This Story already has a thread draft, ${existing}. Edit it (show-thread, then save-thread) instead of writing another. Nothing was saved.`);
    const id = `announcement-story-${story}#x#handle-demo#g1`;
    const posts: DemoPost[] = [{ text: DEMO_THREAD_LINK, kind: "link", picture: null }];
    deliveries.set(id, [{ number: 1, by: "Preview editor", owner: "human", at: stamp(0), replaces: null, text: threadWords(posts), posts }]);
    meta.set(id, { state: "drafted", releaseAt: stamp(0), lockAt: stamp(0), lockedVersion: null });
    startedFor.set(story, id);
    return { ok: true as const, op, ...base, result: { id, announcement: `announcement-story-${story}`, version: 1, state: "drafted", link: DEMO_THREAD_LINK, replaced: null, releaseAt: stamp(0),
      words: `The X thread for ${story} is a draft, ${id}. It goes out when the Story publishes.` } };
  };

  const write = (async (op: string, input: { delivery: string; replaces?: number; text?: string; posts?: unknown; at?: string; zone?: string; story?: string }) => {
    if (op === "announcements_thread_start") return startThread(op, input);
    const entries = deliveries.get(input.delivery);
    if (!entries) return missing(op, input.delivery);
    if (op === "announcements_thread_save") return writeThread(op, input);
    if (op === "announcements_schedule") return schedule(op, input);
    const head = entries[entries.length - 1];
    const refused = refuseSave(op, input.delivery, input.replaces, entries);
    if (refused) return refused;
    if (input.text === head.text) return { ok: true as const, op, ...base, result: { id: input.delivery, status: "unchanged", version: head.number, replaces: null, blocks: [] } };
    const saved = save(input.delivery, "Preview editor", "human", head.number, input.text ?? "");
    return { ok: true as const, op, ...base, result: { id: input.delivery, status: "saved", version: saved.number, replaces: head.number, blocks: [{ owner: "human", pinned: true }] } };
  }) as unknown as AnnouncementsWriteDoor;

  const leftOut = LEFT_OUT.map((item) => ({ ...item }));
  const issue = (delivery: string): Pick<IssueDoor, "read" | "restore"> => {
    const answer = (): DoorAnswer => {
      if (delivery !== DEMO_EMAIL_DELIVERY) return { ok: false, code: "not_found", message: `${delivery} is not an issue of a newsletter: no Story was ever put in it.` };
      const locked = Boolean(meta.get(delivery)?.lockedVersion);
      return { ok: true, view: { title: "weekly", version: headOf(delivery)?.number ?? 0, status: "draft", inserter: locked ? "paused" : "running", entries: [], leftOut: leftOut.map((item) => ({ ...item })) } };
    };
    return {
      read: async () => answer(),
      restore: async (story) => {
        const at = leftOut.findIndex((item) => item.story === story && item.kind === "excluded");
        const head = headOf(delivery);
        if (at < 0 || !head) return { ok: false, message: "Only a Story a person removed can be restored." };
        const [found] = leftOut.splice(at, 1);
        save(delivery, "Preview editor", "human", head.number, `${head.text}\n\n[${found.title}](https://machines.example/${found.story}) He came back for one more winter.`);
        return answer();
      },
    };
  };

  return {
    issue, read, write,
    saveAs: (delivery, by, text) => save(delivery, by, "human", (deliveries.get(delivery) ?? []).length, text).number,
    saveThreadAs: (delivery, by, posts) => {
      const current = (threadOf(delivery) ?? []).map((post) => ({ ...post }));
      const next = posts ?? current.map((post, index) => (index === 0 ? { ...post, text: `${post.text} (reworded by ${by})` } : post));
      return save(delivery, by, "human", (deliveries.get(delivery) ?? []).length, threadWords(next), next).number;
    },
    lock: (delivery) => {
      const where = meta.get(delivery);
      if (where) meta.set(delivery, { ...where, lockedVersion: headOf(delivery)?.number ?? null });
    },
  };
}
