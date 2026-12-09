import type { AnnouncementsDoor } from "./announcement-lines";
import type { AnnouncementsWriteDoor } from "./announcements-write-door-client";

/**
 * The draft editor's seeded Deliveries for `?demo=1` and the local preview: the Deliveries of `lib/announcements-demo.ts`, with words, kept in memory. Nothing is sent or stored anywhere.
 * The answers have the shapes the backend gives (`channel_preview.py`, `delivery_versions.py`): X weighs a link as 23 characters against 280, email shows the subject and the line a reader
 * sees first, a save names the version it replaces and a stale one is refused with the version that replaced it. One rule file is seeded (a word to avoid, at error severity) and one that
 * needs judgement, so the checks show both. X stays off: nothing here could be posted.
 */
export const DEMO_X_DELIVERY = "announcement-demo-stuck#x#handle-demo#g1";
export const DEMO_EMAIL_DELIVERY = "announcement-demo-roundup#email#site-one#g1";

const X_LIMIT = 280;
const LINK = /https?:\/\/\S+/g;
const LINK_WEIGHT = 23;
const AVOID = "we believe";

type Entry = { number: number; by: string; owner: "human" | "machine"; at: string; replaces: number | null; text: string };

const failure = (op: string, code: string, message: string, details: Record<string, unknown> = {}) => ({ ok: false as const, op, error: { code, message, retryable: false, details } });

/** The weight X gives the words: every link counts the same, whatever its length. */
export function xWeight(text: string): number {
  return [...text.replace(LINK, "")].length + (text.match(LINK) ?? []).length * LINK_WEIGHT;
}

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

export type DemoDraftStore = {
  read: AnnouncementsDoor;
  write: AnnouncementsWriteDoor;
  /** Another editor saves the next version: what a stale save is refused for. The demo's stand-in for a second person at work. */
  saveAs(delivery: string, by: string, text: string): number;
};

export function createDemoDraftStore(now: () => number = Date.now): DemoDraftStore {
  const stamp = (hours: number) => new Date(now() + hours * 3_600_000).toISOString().replace(/\.\d{3}Z$/, "Z");
  const deliveries = new Map<string, Entry[]>([
    [DEMO_X_DELIVERY, [{ number: 1, by: "announce", owner: "machine", at: stamp(-3), replaces: null, text: "Slow water is on shelves. https://machines.example/slow-water" }]],
    [DEMO_EMAIL_DELIVERY, [{ number: 1, by: "announce", owner: "machine", at: stamp(-2), replaces: null,
      text: "# [This week on Machines](https://machines.example/weekly)\n\nTwo Stories this week: the harbor safety review and the lighthouse keepers' archive.\n\nRead both on the site." }]],
  ]);
  const channelOf = (id: string) => id.split("#")[1] ?? "";
  const missing = (op: string, id: string) => failure(op, "not_found", `No Delivery ${JSON.stringify(id)} on this site.`);
  const base = { publication: "demo", warnings: [] as { code: string; message: string }[] };

  const save = (id: string, by: string, owner: "human" | "machine", replaces: number, text: string): Entry => {
    const entries = deliveries.get(id) ?? [];
    const entry: Entry = { number: replaces + 1, by, owner, at: stamp(0), replaces, text };
    deliveries.set(id, [...entries, entry]);
    return entry;
  };

  const read = (async (op: string, input: { delivery?: string; version?: number; text?: string }) => {
    const id = String(input.delivery ?? "");
    const entries = deliveries.get(id);
    if (op === "announcements_versions") {
      if (!entries) return missing(op, id);
      const head = entries[entries.length - 1]?.number ?? 0;
      const listing = {
        id, version: head, approvedVersion: null, lockedVersion: null, lockedAt: null, preferredVersion: null, candidates: [],
        versions: entries.map((entry) => ({ number: entry.number, by: entry.by, owner: entry.owner, at: entry.at, replaces: entry.replaces, preferred: false, carried: false, blocks: entry.text.split(/\n\s*\n/).map(() => ({ owner: entry.owner, pinned: entry.owner === "human" })) })),
      };
      if (input.version !== undefined) {
        const found = entries.find((entry) => entry.number === input.version);
        if (!found) return failure(op, "not_found", `${id} has no version ${input.version}.`);
        return { ok: true as const, op, ...base, result: { ...listing, text: found.text } };
      }
      return { ok: true as const, op, ...base, result: listing };
    }
    if (op === "announcements_preview") {
      if (!entries) return missing(op, id);
      const head = entries[entries.length - 1];
      const given = input.text !== undefined;
      const text = given ? input.text! : (input.version !== undefined ? entries.find((entry) => entry.number === input.version)?.text : head?.text) ?? "";
      if (!text.trim()) return failure(op, "invalid_input", "There are no words to show yet: give the words (text) or name a version that has some.", { path: "text" });
      return { ok: true as const, op, ...base, result: preview(id, channelOf(id), text, input.version ?? head?.number ?? 0, !given) };
    }
    return failure(op, "unknown_operation", `The demo has no ${op}.`);
  }) as unknown as AnnouncementsDoor;

  const write = (async (op: string, input: { delivery: string; replaces?: number; text?: string }) => {
    const entries = deliveries.get(input.delivery);
    if (!entries) return missing(op, input.delivery);
    const head = entries[entries.length - 1];
    if (input.replaces === undefined) return failure(op, "invalid_input", "A save names the version it replaces (replaces): read the versions first.", { path: "replaces" });
    if (input.replaces !== head.number) {
      const replacing = entries.find((entry) => entry.number === input.replaces! + 1) ?? head;
      return failure(op, "stale_version", `${input.delivery} is at version ${head.number}: version ${replacing.number}, saved by ${replacing.by} at ${replacing.at}, replaced version ${input.replaces}, the one you read.`,
        { head: head.number, replacedBy: { number: replacing.number, by: replacing.by, at: replacing.at } });
    }
    if (input.text === head.text) return { ok: true as const, op, ...base, result: { id: input.delivery, status: "unchanged", version: head.number, replaces: null, blocks: [] } };
    const saved = save(input.delivery, "Preview editor", "human", head.number, input.text ?? "");
    return { ok: true as const, op, ...base, result: { id: input.delivery, status: "saved", version: saved.number, replaces: head.number, blocks: [{ owner: "human", pinned: true }] } };
  }) as unknown as AnnouncementsWriteDoor;

  return { read, write, saveAs: (delivery, by, text) => save(delivery, by, "human", (deliveries.get(delivery) ?? []).length, text).number };
}
