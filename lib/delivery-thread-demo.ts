/**
 * The demo workspace's X thread (`?demo=1` and the local preview): one seeded thread Delivery, the Story's illustrations, and the answers `announcements_thread_show`, `announcements_preview`
 * (with `posts`), `announcements_thread_save` and `announcements_schedule` give, with the backend's rules and sentences (`thread.py`, `edit_handlers.py`). In memory: nothing is sent or stored.
 */
import { LINK, X_LIMIT, xWeight } from "./x-weight";

export const DEMO_THREAD_DELIVERY = "announcement-demo-tides#x#handle-demo#g1";
/** A thread that has already gone: its send time is not moved again. */
export const DEMO_SENT_THREAD_DELIVERY = "announcement-demo-sent#x#handle-demo#g1";
export const DEMO_THREAD_LINK = "https://machines.example/tide-tables";
/** Another post of the same account that is waiting to go, for the post-spacing check. */
export const DEMO_WAITING_POST = "announcement-demo-weekly#x#handle-demo#g1";
export const DEMO_SPACING_MINUTES = 60;
export const DEMO_LOCK_LEAD_MINUTES = 5;
export const THREAD_SEPARATOR = "\n\n---\n\n";

export type DemoPost = { text: string; kind: string; picture: { source: string; sourceDark: string | null; alt: string; caption: string } | null };
export type DemoIllustration = { source: string; sourceDark: string | null; alt: string; caption: string };

const KINDS = ["lead", "illustration", "summary", "link"];
const ALT_LIMIT = 1000;
const PRICES = { createPost: 0.015, createPostWithUrl: 0.2, mediaUpload: 0.005 };

export const DEMO_ILLUSTRATIONS: DemoIllustration[] = [
  { source: "/demo-illustrations/tide-chart.svg", sourceDark: null, alt: "A hand-drawn tide chart with two waves", caption: "A keeper's tide chart" },
  { source: "/demo-illustrations/lamp-room.svg", sourceDark: null, alt: "The lamp room of a lighthouse at night, its beam sweeping out to sea", caption: "The lamp room" },
  { source: "/demo-illustrations/harbor-map.svg", sourceDark: null, alt: "A harbor map with the safe channel drawn as a dotted line", caption: "The safe channel" },
];

export function demoThreadPosts(): DemoPost[] {
  const [tide, lamp] = DEMO_ILLUSTRATIONS;
  const picture = (entry: DemoIllustration) => ({ ...entry });
  return [
    { kind: "lead", text: "Slow water changes how a harbor feels. Tide tables turn a century of hand-kept logs into the numbers a harbor plans by.", picture: null },
    { kind: "illustration", text: "The keepers logged every tide by hand, on charts like this one.", picture: picture(tide) },
    { kind: "illustration", text: "Their lamp schedules show how the light followed the weather.", picture: picture(lamp) },
    { kind: "summary", text: "The logs took two years to digitise, page by page.", picture: null },
    { kind: "link", text: `Read the whole story: ${DEMO_THREAD_LINK}`, picture: null },
  ];
}

export const threadWords = (posts: DemoPost[]): string => posts.map((post) => post.text).join(THREAD_SEPARATOR);

const over = (text: string): number => Math.max(0, xWeight(text) - X_LIMIT);

type Analysis = { posts: Record<"length" | "words" | "picture", string[]>[]; thread: Record<"count" | "link" | "duplicates" | "alt", string[]> };

/** Every rule of a thread, apart (`thread.analyze`): each post's own problems, and the rules of the whole. */
export function analyze(posts: DemoPost[], link: string | null, available: DemoIllustration[]): Analysis {
  const perPost = posts.map(() => ({ length: [] as string[], words: [] as string[], picture: [] as string[] }));
  const whole = { count: [] as string[], link: [] as string[], duplicates: [] as string[], alt: [] as string[] };
  if (posts.length < 2) whole.count.push("A thread has at least two posts: the lead and the post with the Story's link");
  const last = posts.length - 1;
  const seen = new Map<string, number>();
  const known = new Set(available.map((entry) => entry.source));
  posts.forEach((post, index) => {
    const number = index + 1;
    const here = perPost[index];
    if (over(post.text)) here.length.push(`Post ${number} is too long for X by ${over(post.text)} (it weighs ${xWeight(post.text)} of ${X_LIMIT})`);
    if (!post.text.trim()) here.words.push(`Post ${number} has no words`);
    if (post.text.split("\n").some((line) => line.trim() === "---")) here.words.push(`Post ${number} has a line holding only ---, which separates posts; take it out`);
    if (index !== last && (post.text.match(LINK) || /www\./.test(post.text))) whole.link.push(`Post ${number} has a link; only the last post carries the Story's link`);
    if (post.kind === "link" && index !== last) here.words.push(`Post ${number} is of kind link, which only the last post is`);
    if (post.picture) {
      const { source, alt } = post.picture;
      if (!source) here.picture.push(`The picture of post ${number} names no source`);
      else if (!known.has(source)) here.picture.push(`The picture of post ${number}, ${source}, is not one of the Story's published illustrations`);
      if (!alt) whole.alt.push(`The picture of post ${number}${source ? `, ${source},` : ""} has no alt text`);
      else if (alt.length > ALT_LIMIT) whole.alt.push(`The alt text of post ${number}'s picture is ${alt.length} characters; X allows ${ALT_LIMIT}`);
      if (source) {
        if (seen.has(source)) whole.duplicates.push(`The picture ${source} is on post ${seen.get(source)} and on post ${number}; a picture is used once`);
        else seen.set(source, number);
      }
    }
  });
  if (posts.length) {
    const final = posts[last];
    if (final.kind !== "link") whole.link.push(`The last post (post ${last + 1}) is of kind ${final.kind || "none"}; it must be the link post`);
    const found = final.text.match(LINK) ?? [];
    if (found.length !== 1) whole.link.push(`The last post must carry the Story's link once; it has ${found.length}`);
    else if (link !== null && found[0] !== link) whole.link.push(`The last post's link is ${found[0]}, not the Story's canonical link ${link}`);
  }
  return { posts: perPost, thread: whole };
}

/** The problems that refuse a save, whole thread first and then each post in order (`thread.problems_of`); the shape problems of `parse_posts` come alone, first. */
export function refusals(posts: DemoPost[], link: string | null): string[] {
  const shape: string[] = [];
  posts.forEach((post, index) => {
    const number = index + 1;
    if (!post.text.trim()) shape.push(`Post ${number} has no words`);
    if (!KINDS.includes(post.kind)) shape.push(`Post ${number} is of kind '${post.kind}'; a post is one of ${KINDS.join(", ")}`);
    if (post.picture?.source && !DEMO_ILLUSTRATIONS.some((entry) => entry.source === post.picture?.source)) {
      shape.push(`The picture of post ${number}, ${post.picture.source}, is not one of the Story's published illustrations; its illustrations are ${DEMO_ILLUSTRATIONS.map((entry) => entry.source).join(", ")}`);
    }
  });
  if (shape.length) return shape;
  const found = analyze(posts, link, DEMO_ILLUSTRATIONS);
  return [...Object.values(found.thread).flat(), ...found.posts.flatMap((entry) => Object.values(entry).flat())];
}

export function estimate(posts: DemoPost[], prices: Partial<typeof PRICES> = PRICES) {
  const uploads = posts.filter((post) => post.picture).length;
  const missing = uploads && prices.mediaUpload === undefined ? ["mediaUpload"] : [];
  const total = missing.length ? null : (Math.max(0, posts.length - 1) * (prices.createPost ?? 0) + (prices.createPostWithUrl ?? 0) + uploads * (prices.mediaUpload ?? 0)).toFixed(3);
  return { posts: posts.length, uploads, total, missing, pricesAsOf: "2026-11-12" };
}

export function estimateWords(found: ReturnType<typeof estimate>): string {
  if (found.missing.length) return `The thread cannot be priced: set the ${found.missing.map((name) => `${name} price`).join(", ")} in the announcement settings.`;
  return `Estimated cost of the thread: $${found.total} for ${found.posts} posts and ${found.uploads} picture uploads.`;
}

/** The thread as X will show it (`edit_handlers._thread_preview`): each post numbered N/M with its weight, picture and checks, the checks of the whole, and the cost. */
export function threadPreview(posts: DemoPost[], link: string | null) {
  const found = analyze(posts, link, DEMO_ILLUSTRATIONS);
  const shown = posts.map((post, index) => {
    const problems = found.posts[index];
    const checks = (["length", "words", "picture"] as const).map((name) => ({ name, passed: problems[name].length === 0, problems: problems[name] }));
    return {
      number: index + 1, of: posts.length, label: `${index + 1}/${posts.length}`, kind: post.kind, text: post.text, weight: xWeight(post.text), limit: X_LIMIT, over: over(post.text),
      picture: post.picture ? { ...post.picture } : null, checks, passed: checks.every((check) => check.passed),
    };
  });
  const whole = (["count", "link", "duplicates", "alt"] as const).map((name) => ({ name, passed: found.thread[name].length === 0, problems: found.thread[name] }));
  const priced = estimate(posts);
  return {
    posts: shown, checks: whole, estimate: priced, estimateWords: estimateWords(priced), link, words: `A thread of ${posts.length} posts, each at most ${X_LIMIT}`,
    passed: shown.every((entry) => entry.passed) && whole.every((check) => check.passed),
  };
}

// --- time -------------------------------------------------------------------------------------------------------------------------------------------

const isoSeconds = (date: Date): string => date.toISOString().replace(/\.\d{3}Z$/, "Z");

/** The UTC instant a wall-clock time (`YYYY-MM-DDTHH:mm`) means in an IANA zone, or null when the text is not a time or the zone is unknown. */
export function instantOf(typed: string, zone: string): Date | null {
  const text = typed.trim().replace(" ", "T");
  if (/(Z|[+-]\d{2}:?\d{2})$/.test(text)) {
    const date = new Date(text);
    return Number.isNaN(date.getTime()) ? null : date;
  }
  const match = text.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  if (!match) return null;
  const wall = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]), Number(match[4]), Number(match[5]));
  try {
    const offsetAt = (instant: number): number => {
      const parts = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })
        .formatToParts(new Date(instant)).map((part) => [part.type, Number(part.value)]));
      return Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second) - instant;
    };
    let guess = wall - offsetAt(wall);
    guess = wall - offsetAt(guess);
    return new Date(guess);
  } catch {
    return null;
  }
}

const minutesBetween = (a: Date, b: Date): number => Math.floor(Math.abs(a.getTime() - b.getTime()) / 60_000);

/** The words of `announcements_schedule`'s answer and the spacing conflicts: the waiting post nearer than the account's spacing is named, and the move is still made. */
export function spacingConflicts(release: Date, waitingAt: Date): string[] {
  if (minutesBetween(release, waitingAt) >= DEMO_SPACING_MINUTES) return [];
  return [`${DEMO_WAITING_POST} is due at ${isoSeconds(waitingAt)}, ${minutesBetween(release, waitingAt)} minutes from this one; the account asks for ${DEMO_SPACING_MINUTES} minutes between posts.`];
}

export { isoSeconds };
