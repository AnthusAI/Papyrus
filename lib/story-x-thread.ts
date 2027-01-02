/**
 * The Story editor's "X announcement" step (PPY-0459bb): what the editor sees of the Story's X announcement before and after the thread is written, and the one call that starts it.
 *
 * A thread is a person's work, written alongside the article and stored with the Story as its X Delivery, a draft made by the person (`announcements_thread_start`). A Story has one
 * Announcement and one live X Delivery, so what the step offers depends on what X already has for the Story: nothing (write the thread), an automatic single post that has not gone (a
 * thread replaces it), a post that went (a thread would be a second announcement: refused), a stopped one, or the thread itself (edited in the thread editor). The backend decides each
 * case and says it in words; this module only reads the lines the Story's drawer already reads and passes the backend's sentences on.
 */
import type { AnnouncementEntry, DeliveryLine } from "./announcement-lines";
import type { AnnouncementsWriteDoor } from "./announcements-write-door-client";

export type XStep =
  | { kind: "none" }
  | { kind: "single"; line: DeliveryLine }
  | { kind: "announced"; line: DeliveryLine }
  | { kind: "withdrawn"; line: DeliveryLine }
  | { kind: "thread"; id: string };

const WENT = new Set(["sent", "sending"]);

/** The Story's live X line: the newest generation of the X Deliveries under its Announcements, leaving out one a correction replaced. */
export function liveXLine(entries: AnnouncementEntry[]): DeliveryLine | null {
  const lines = entries.flatMap((entry) => entry.deliveries).filter((line) => line.channel === "x" && line.state !== "superseded");
  if (!lines.length) return null;
  return lines.reduce((newest, line) => ((line.generation ?? 1) >= (newest.generation ?? 1) ? line : newest));
}

/** What the step shows for a Story. `thread` is whether the line's Delivery is a thread a person wrote (the draft editor's own listing says so). */
export function stepOf(line: DeliveryLine | null, thread: boolean): XStep {
  if (!line) return { kind: "none" };
  if (WENT.has(line.state)) return { kind: "announced", line };
  if (line.state === "withdrawn") return { kind: "withdrawn", line };
  return thread ? { kind: "thread", id: line.id } : { kind: "single", line };
}

export type StartOutcome = { kind: "started"; id: string; words: string; replaced: string | null } | { kind: "refused"; message: string };

/** Starts the Story's thread: the one write. The backend's refusal (a post that went, a withdrawn announcement, a thread that already exists) is its own sentence and is shown as it is. */
export async function startThread(door: AnnouncementsWriteDoor, lineage: string): Promise<StartOutcome> {
  let envelope;
  try {
    envelope = await door("announcements_thread_start", { story: lineage });
  } catch (error) {
    return { kind: "refused", message: `The thread could not be started. ${error instanceof Error ? error.message : ""}`.trim() };
  }
  if (envelope.ok) return { kind: "started", id: envelope.result.id, words: envelope.result.words ?? "", replaced: envelope.result.replaced ?? null };
  return { kind: "refused", message: envelope.error.message };
}
