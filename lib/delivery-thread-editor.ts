/**
 * The thread editor's logic (PPY-151d6e): an X thread is a list of posts, each with its words, its kind and at most one picture chosen from the Story's illustrations. This module holds
 * the shapes, the edits a person makes to the list (add after a card, delete, move, attach, replace, remove a picture), the calls the editor makes
 * (`announcements_thread_show`, `announcements_preview` with `posts`, `announcements_thread_save`, `announcements_schedule`) and the plain sentences it adds. The rules are the backend's
 * (`thread.py`): the page asks and shows what the backend answers, so the console, the command line and the agents' tools refuse a thread for the same reasons. `components/delivery-thread-editor.tsx` draws it.
 */
import { readDoor, type AnnouncementsDoor } from "./announcement-lines";
import type { AnnouncementsWriteDoor } from "./announcements-write-door-client";
import type { PreviewCheck } from "./delivery-editor";

export type PostKind = "lead" | "illustration" | "summary" | "link";
export type Picture = { source: string; sourceDark: string | null; alt: string; caption: string };
/** One card of the thread. `key` identifies the card on the page while it is edited and moved; it is never sent. */
export type ThreadPost = { key: string; kind: PostKind; text: string; picture: Picture | null };
export type Illustration = { source: string; sourceDark: string | null; alt: string; caption: string; usedByPost: number | null };

export type ThreadDocument = {
  id: string;
  /** The version these posts are. */
  version: number;
  /** The newest version: the one a save names as the version it replaces. */
  headVersion: number;
  link: string | null;
  posts: ThreadPost[];
  illustrations: Illustration[];
};

let issued = 0;
export const newKey = (): string => `post-${++issued}`;

type Wire = Record<string, unknown>;
const asText = (value: unknown): string => (typeof value === "string" ? value : "");

function pictureOf(raw: unknown): Picture | null {
  if (!raw || typeof raw !== "object") return null;
  const picture = raw as Wire;
  return { source: asText(picture.source), sourceDark: typeof picture.sourceDark === "string" && picture.sourceDark ? picture.sourceDark : null, alt: asText(picture.alt), caption: asText(picture.caption) };
}

export function postsFromWire(raw: Wire[]): ThreadPost[] {
  return raw.map((post) => ({ key: newKey(), kind: asText(post.kind) as PostKind, text: asText(post.text), picture: pictureOf(post.picture) }));
}

/** The posts as a save and a preview take them: text, kind and picture, in order. */
export function postsToWire(posts: ThreadPost[]): Wire[] {
  return posts.map((post) => ({ text: post.text, kind: post.kind, picture: post.picture ? { source: post.picture.source, sourceDark: post.picture.sourceDark, alt: post.picture.alt, caption: post.picture.caption } : null }));
}

/** The same posts: the same words, kinds and pictures in the same order (the keys are the page's own). */
export function samePosts(a: ThreadPost[], b: ThreadPost[]): boolean {
  return JSON.stringify(postsToWire(a)) === JSON.stringify(postsToWire(b));
}

/** The thread as the editor opens it (the newest version, or an older one to start from). Throws the plain sentence of why it could not be read. */
export async function loadThread(door: AnnouncementsDoor, id: string, version?: number): Promise<ThreadDocument> {
  const shown = await readDoor(door, "announcements_thread_show", version === undefined ? { delivery: id } : { delivery: id, version });
  return {
    id, version: shown.version, headVersion: shown.headVersion, link: shown.link ?? null, posts: postsFromWire(shown.posts),
    illustrations: shown.illustrations.map((entry) => ({ source: asText(entry.source), sourceDark: typeof entry.sourceDark === "string" && entry.sourceDark ? entry.sourceDark : null, alt: asText(entry.alt), caption: asText(entry.caption), usedByPost: typeof entry.usedByPost === "number" ? entry.usedByPost : null })),
  };
}

// --- the edits a person makes to the list -----------------------------------------------------------------------------------------------------------

/** The Story's link goes in the last post, which is the link post and stays last: nothing is added after it, and it is not moved or deleted. */
export const isLinkPost = (post: ThreadPost): boolean => post.kind === "link";

/** A new post after the card at `index`, with no words yet. After the link post it goes just before it, since the link post is the last. Returns the posts and the key of the new one. */
export function addPostAfter(posts: ThreadPost[], index: number): { posts: ThreadPost[]; key: string } {
  const added: ThreadPost = { key: newKey(), kind: "summary", text: "", picture: null };
  const at = posts[index] && isLinkPost(posts[index]) ? index : index + 1;
  return { posts: [...posts.slice(0, at), added, ...posts.slice(at)], key: added.key };
}

export const canRemove = (posts: ThreadPost[], index: number): boolean => Boolean(posts[index]) && !isLinkPost(posts[index]);

export function removePost(posts: ThreadPost[], index: number): ThreadPost[] {
  return canRemove(posts, index) ? posts.filter((_, at) => at !== index) : posts;
}

export function canMove(posts: ThreadPost[], index: number, direction: -1 | 1): boolean {
  const target = index + direction;
  return target >= 0 && target < posts.length && !isLinkPost(posts[index]) && !isLinkPost(posts[target]);
}

export function movePost(posts: ThreadPost[], index: number, direction: -1 | 1): ThreadPost[] {
  if (!canMove(posts, index, direction)) return posts;
  const moved = [...posts];
  [moved[index], moved[index + direction]] = [moved[index + direction], moved[index]];
  return moved;
}

export function changeText(posts: ThreadPost[], index: number, text: string): ThreadPost[] {
  return posts.map((post, at) => (at === index ? { ...post, text } : post));
}

/** The number of the post that carries this picture now (from 1), or null. `except` leaves out the card being chosen for. */
export function pictureUsedBy(posts: ThreadPost[], source: string, except?: number): number | null {
  const found = posts.findIndex((post, at) => at !== except && post.picture?.source === source);
  return found < 0 ? null : found + 1;
}

/** Attaches (or replaces with) a Story illustration, its alt text and caption filled in for the person to edit. A summary post that gets a picture becomes an illustration post. */
export function attachPicture(posts: ThreadPost[], index: number, illustration: Illustration): ThreadPost[] {
  return posts.map((post, at) => at !== index ? post : {
    ...post, kind: post.kind === "summary" ? "illustration" : post.kind,
    picture: { source: illustration.source, sourceDark: illustration.sourceDark, alt: illustration.alt, caption: illustration.caption },
  });
}

export function removePicture(posts: ThreadPost[], index: number): ThreadPost[] {
  return posts.map((post, at) => at !== index ? post : { ...post, kind: post.kind === "illustration" ? "summary" : post.kind, picture: null });
}

export function changeAlt(posts: ThreadPost[], index: number, alt: string): ThreadPost[] {
  return posts.map((post, at) => (at === index && post.picture ? { ...post, picture: { ...post.picture, alt } } : post));
}

/** What a picture is called on the page when it has no alt text yet: its file name. */
export function pictureName(source: string): string {
  const name = source.split("?")[0].split("/").filter(Boolean).pop();
  return name || source;
}

// --- the preview ------------------------------------------------------------------------------------------------------------------------------------

export type ThreadPreviewPost = {
  number: number; of: number; label: string; kind: string; text: string; weight: number; limit: number; over: number;
  picture: { source?: string; alt?: string } | null; checks: PreviewCheck[]; passed: boolean;
};
export type ThreadEstimate = { posts?: number; uploads?: number; total: string | null; missing: string[]; unavailable?: string };
export type ThreadPreview = {
  posts: ThreadPreviewPost[];
  /** The whole thread: count, link, duplicates, alt. */
  checks: PreviewCheck[];
  /** The writing rules, which apply to the words of every post. */
  rules: PreviewCheck | null;
  estimate: ThreadEstimate;
  estimateWords: string;
  /** Every post and every whole-thread check and the writing rules passed. */
  passed: boolean;
};

export const WHOLE_CHECK_NAMES: Record<string, string> = { count: "Number of posts", link: "Link in the last post", duplicates: "No picture twice", alt: "Alt text on every picture", rules: "Writing rules" };
export const POST_CHECK_NAMES: Record<string, string> = { length: "Length", words: "Words", picture: "Picture" };

/** The thread as X will show it, for the posts as they are now (unsaved): each numbered N/M with its weight, picture and checks, the checks of the whole, and what it would cost. */
export async function previewThread(door: AnnouncementsDoor, id: string, posts: ThreadPost[]): Promise<ThreadPreview> {
  const answer = await readDoor(door, "announcements_preview", { delivery: id, posts: postsToWire(posts) });
  const shown = answer.thread as { posts?: ThreadPreviewPost[]; checks?: PreviewCheck[]; estimate?: ThreadEstimate; estimateWords?: string; passed?: boolean } | undefined;
  if (!shown?.posts) throw new Error("The announcements service did not show this as a thread.");
  const rules = (answer.checks as unknown as PreviewCheck[]).find((check) => check.name === "rules") ?? null;
  return {
    posts: shown.posts, checks: shown.checks ?? [], rules, estimate: shown.estimate ?? { total: null, missing: [] }, estimateWords: shown.estimateWords ?? "",
    passed: Boolean(shown.passed) && (rules?.passed ?? true),
  };
}

/** The money in a sentence: nothing is guessed when a price is missing. */
export function costLine(preview: ThreadPreview): string {
  if (preview.estimate.total !== null && preview.estimate.total !== undefined && !preview.estimate.unavailable && !preview.estimate.missing.length) {
    return `Estimated cost: $${preview.estimate.total} for ${preview.estimate.posts ?? preview.posts.length} posts and ${preview.estimate.uploads ?? 0} picture uploads.`;
  }
  return preview.estimateWords || "The cost could not be estimated.";
}

// --- saving -----------------------------------------------------------------------------------------------------------------------------------------

export type ThreadSaveOutcome =
  | { kind: "saved"; version: number }
  | { kind: "unchanged"; version: number }
  | { kind: "stale"; message: string; head: number | null }
  | { kind: "locked"; message: string }
  | { kind: "refused"; message: string; problems: string[] };

/**
 * Saves the thread as the next version, naming the version read. A refusal is returned in words with every problem on its own (never thrown, so the page keeps what the person did):
 * the page shows each beside the post it concerns. A stale save names who saved the version that replaced the one read.
 */
export async function saveThread(door: AnnouncementsWriteDoor, id: string, replaces: number, posts: ThreadPost[], staleSentence: (named: number, details: { head?: number; replacedBy?: { number?: number; by?: string; at?: string } | null }) => string): Promise<ThreadSaveOutcome> {
  let envelope;
  try {
    envelope = await door("announcements_thread_save", { delivery: id, replaces, posts: postsToWire(posts) });
  } catch (error) {
    return { kind: "refused", message: `Not saved. ${error instanceof Error && error.message ? error.message : "The announcements service did not answer."}`, problems: [] };
  }
  if (envelope.ok) {
    const { status, version } = envelope.result;
    if (status === "unchanged") return { kind: "unchanged", version: version ?? replaces };
    if (status === "saved" || status === "preferred") return { kind: "saved", version: version ?? replaces + 1 };
    return { kind: "refused", message: `Not saved. ${envelope.result.reason ?? `The save was ${status}.`}`, problems: [] };
  }
  const { code, message, details } = envelope.error;
  if (code === "stale_version") return { kind: "stale", message: staleSentence(replaces, details as { head?: number; replacedBy?: { number?: number; by?: string; at?: string } | null }), head: (details as { head?: number }).head ?? null };
  if (code === "locked") return { kind: "locked", message: `Not saved. ${message}` };
  const listed = Array.isArray(details?.problems) ? (details.problems as unknown[]).filter((problem): problem is string => typeof problem === "string") : [];
  return { kind: "refused", message: listed.length ? "Not saved. Nothing was saved: fix what is named beside each post." : `Not saved. ${message}`, problems: listed };
}

/** Each refused problem, set beside the post it names: a problem that names a post (or two) belongs to those cards; the rest belong to the whole thread. Post numbers count from 1. */
export function problemsByPost(problems: string[]): { byPost: Map<number, string[]>; whole: string[] } {
  const byPost = new Map<number, string[]>();
  const whole: string[] = [];
  for (const problem of problems) {
    const numbers = [...new Set([...problem.matchAll(/\bposts? (\d+)/gi), ...problem.matchAll(/\band on post (\d+)/gi)].map((found) => Number(found[1])))];
    if (!numbers.length) { whole.push(problem); continue; }
    for (const number of numbers) byPost.set(number, [...(byPost.get(number) ?? []), problem]);
  }
  return { byPost, whole };
}

// --- scheduling -------------------------------------------------------------------------------------------------------------------------------------

export type ScheduleOutcome =
  | { kind: "scheduled"; releaseAt: string; lockAt: string; words: string; conflicts: string[]; minutes: number | null }
  | { kind: "refused"; message: string };

/** The time zone of this browser, such as America/New_York: the zone a time the person types is read in. */
export function browserZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

/** A Delivery's time as the picker takes it (`YYYY-MM-DDTHH:mm`, in the browser's zone), or "" when there is none. */
export function pickerValue(iso: string | null | undefined, zone: string = browserZone()): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(date).map((part) => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

/** A time in the person's own zone, in words: "Mon 14 Dec, 09:00". */
export function whenInZone(iso: string | null | undefined, zone: string = browserZone()): string {
  if (!iso) return "no time yet";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZoneName: "short" }).format(date);
}

/** Moves the Delivery's send time to the time the person picked, read in `zone`. A person's decision only; refused in words for a past time or a Delivery that has gone. */
export async function scheduleDelivery(door: AnnouncementsWriteDoor, id: string, picked: string, zone: string): Promise<ScheduleOutcome> {
  if (!picked.trim()) return { kind: "refused", message: "Pick the date and time it should go out." };
  let envelope;
  try {
    envelope = await door("announcements_schedule", { delivery: id, at: picked, zone });
  } catch (error) {
    return { kind: "refused", message: `Not scheduled. ${error instanceof Error && error.message ? error.message : "The announcements service did not answer."}` };
  }
  if (!envelope.ok) return { kind: "refused", message: `Not scheduled. ${envelope.error.message}` };
  const { releaseAt, lockAt, words, spacing } = envelope.result;
  const conflicts = Array.isArray(spacing?.conflicts) ? (spacing.conflicts as unknown[]).filter((entry): entry is string => typeof entry === "string") : [];
  return { kind: "scheduled", releaseAt, lockAt, words, conflicts, minutes: typeof spacing?.minutes === "number" ? spacing.minutes : null };
}
