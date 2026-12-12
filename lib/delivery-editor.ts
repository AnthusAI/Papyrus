/**
 * The newsroom's draft editor for one Delivery (PPY-9c6b89): read its versions, edit the words, see them the way the channel will show them beside the checks that apply, and save
 * the next version. It calls the same operations the command line and the agents call (`announcements_versions`, `announcements_preview`, `announcements_draft`); the backend says what
 * a save means (a person's save is the person's and pinned; a stale save is refused naming the version that replaced the one read). This module holds the shapes, the calls and the
 * plain sentences the page adds; `components/delivery-draft-editor.tsx` draws them.
 */
import { channelName, readDoor, type AnnouncementsDoor } from "./announcement-lines";
import type { AnnouncementsWriteDoor } from "./announcements-write-door-client";

export type VersionLine = {
  number: number;
  by: string;
  owner: "human" | "machine";
  at: string;
  replaces?: number | null;
  preferred?: boolean;
  carried?: boolean;
  blocks: { owner: "human" | "machine"; pinned: boolean }[];
};

export type Loaded = {
  id: string;
  /** The newest version; 0 for a draft with no words yet. */
  version: number;
  lockedVersion: number | null;
  approvedVersion: number | null;
  /** The versions, newest first. */
  versions: VersionLine[];
  /** The newest version's words ("" when it has none yet). */
  text: string;
  /** True for an X Delivery whose version is a thread of posts: the editor shows its posts as cards (PPY-151d6e). */
  thread: boolean;
  /** Where the Delivery is (drafted, ready, sent, ...), and when it goes out and locks: null when none is set. */
  state: string | null;
  releaseAt: string | null;
  lockAt: string | null;
};

export type Rendering = {
  kind: "x" | "email" | "plain" | string;
  words: string;
  lines: string[];
  weight?: number;
  limit?: number;
  over?: number;
  card?: string | null;
  subject?: string;
  preview?: string;
  url?: string | null;
};

export type PreviewCheck = { name: string; passed: boolean; problems: string[] };
export type RuleApplied = { name: string; severity?: string | null; scope?: string };
export type RuleFinding = { guideline: string; severity: string; message: string };
export type NotChecked = { guideline: string; reason: string };

export type Previewed = {
  channel: string;
  rendering: Rendering;
  checks: PreviewCheck[];
  applied: RuleApplied[];
  findings: RuleFinding[];
  notChecked: NotChecked[];
  passed: boolean;
};

/** The channel of a Delivery and its account, read from its id: `<announcement>#<channel>#<account>#g<generation>`. */
export function deliveryParts(id: string): { channel: string; account: string } | null {
  const parts = id.split("#");
  return parts.length >= 4 ? { channel: parts[1], account: parts[2] } : null;
}

export function deliveryTitle(id: string): string {
  const parts = deliveryParts(id);
  return parts ? `${channelName(parts.channel)} draft, ${parts.account}` : "Draft";
}

/** Who saved a version, in words: a person's save is theirs and pinned, a machine's is a draft that a person may change. */
export function ownerWords(entry: Pick<VersionLine, "by" | "owner">): string {
  return entry.owner === "human" ? `Edited by ${entry.by}` : `Drafted by the machine (${entry.by})`;
}

export function ownerMark(entry: Pick<VersionLine, "owner">): "user-pen" | "bot" {
  return entry.owner === "human" ? "user-pen" : "bot";
}

function asVersions(raw: Record<string, unknown>[]): VersionLine[] {
  return (raw as unknown as VersionLine[]).map((entry) => ({ ...entry, blocks: entry.blocks ?? [] })).sort((a, b) => b.number - a.number);
}

/** The Delivery as the editor opens it: the versions, and the words of the newest. Throws the plain sentence of why it could not be read. */
export async function loadDelivery(door: AnnouncementsDoor, id: string): Promise<Loaded> {
  const listing = await readDoor(door, "announcements_versions", { delivery: id });
  const versions = asVersions(listing.versions);
  let text = "";
  if (versions.length) text = (await readDoor(door, "announcements_versions", { delivery: id, version: listing.version })).text ?? "";
  return {
    id, version: versions.length ? listing.version : 0, lockedVersion: listing.lockedVersion ?? null, approvedVersion: listing.approvedVersion ?? null, versions, text,
    thread: listing.thread === true, state: listing.state ?? null, releaseAt: listing.releaseAt ?? null, lockAt: listing.lockAt ?? null,
  };
}

/** The words of one older version, for the editor to offer as the text to start from. */
export async function loadVersionText(door: AnnouncementsDoor, id: string, version: number): Promise<string> {
  return (await readDoor(door, "announcements_versions", { delivery: id, version })).text ?? "";
}

/** The words shown the way the channel shows them, with the checks that apply. Nothing is saved. */
export async function previewWords(door: AnnouncementsDoor, id: string, text: string): Promise<Previewed> {
  const answer = await readDoor(door, "announcements_preview", { delivery: id, text });
  const rules = answer.rules as { applied?: RuleApplied[]; findings?: RuleFinding[]; notChecked?: NotChecked[] };
  return {
    channel: answer.channel, rendering: answer.rendering as unknown as Rendering, checks: answer.checks as unknown as PreviewCheck[],
    applied: rules.applied ?? [], findings: rules.findings ?? [], notChecked: rules.notChecked ?? [], passed: answer.passed,
  };
}

export type SaveOutcome =
  | { kind: "saved"; version: number }
  | { kind: "unchanged"; version: number }
  | { kind: "stale"; message: string; head: number | null }
  | { kind: "refused"; message: string };

type Replaced = { number?: number; by?: string; at?: string };

/** What a stale save says, plainly: who saved which version while the editor was working, and what to do. The words typed stay in the editor. */
export function staleWords(named: number, details: { head?: number; replacedBy?: Replaced | null }, when: (iso: string) => string): string {
  const replaced = details.replacedBy;
  const head = details.head ?? replaced?.number ?? null;
  const who = replaced?.by ? ` by ${replaced.by}${replaced.at ? `, ${when(replaced.at)}` : ""}` : "";
  const newest = head !== null ? `version ${head}` : "a newer version";
  return `Not saved. You were editing version ${named}, and ${newest} was saved${who} while you worked. Your words are still here: open the newest version to see what changed, then save again.`;
}

/** Saves the words as the next version, naming the version read. A refusal is returned as a sentence, never thrown, so the page keeps what the person typed. */
export async function saveWords(door: AnnouncementsWriteDoor, id: string, replaces: number, text: string, when: (iso: string) => string): Promise<SaveOutcome> {
  let envelope;
  try {
    envelope = await door("announcements_draft", { delivery: id, replaces, text });
  } catch (error) {
    return { kind: "refused", message: `Not saved. ${error instanceof Error && error.message ? error.message : "The announcements service did not answer."}` };
  }
  if (envelope.ok) {
    const { status, version } = envelope.result;
    if (status === "unchanged") return { kind: "unchanged", version: version ?? replaces };
    if (status === "saved" || status === "preferred") return { kind: "saved", version: version ?? replaces + 1 };
    return { kind: "refused", message: `Not saved. ${envelope.result.reason ?? `The save was ${status}.`}` };
  }
  const { code, message, details } = envelope.error;
  if (code === "stale_version") return { kind: "stale", message: staleWords(replaces, details as { head?: number; replacedBy?: Replaced | null }, when), head: (details as { head?: number }).head ?? null };
  return { kind: "refused", message: `Not saved. ${message}` };
}
