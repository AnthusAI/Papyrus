/**
 * What the Story drawer and the Announcements list read (PPY-e4ae3a): one line for each Delivery, in words and marks. The words and the name of each mark (a Lucide icon) are said
 * once, by the backend (`src/papyrus_content/announcements/lines.py`), so the console, `papyrus announcements` and the agents' tools show the same sentence. This module holds the
 * shapes of the answer, the door that asks for it, and the few plain labels the page adds (a channel's name, a kind's name).
 */
import type { AnnouncementsAccountStatusResult, AnnouncementsLearnedListResult, AnnouncementsLearnedRulesShowResult, AnnouncementsPreviewResult, AnnouncementsThreadShowResult, AnnouncementsVersionsResult, ImageEnvelope, ImageOperations } from "./images/operations.generated";

import { newsroomHref } from "./newsroom-base-path";

export type Marked = { words: string; mark: string };

/** A Delivery's review: `approval` is none, soft or hard (the words say what that means). Null for a Delivery that will not go. */
export type ReviewLine = Marked & { approval: "none" | "soft" | "hard" | string };

/** What needs a person's eye: Overdue (due, with no attempt), Outcome unknown (an attempt with no answer yet, until Caducus settles it), or a failed check. */
export type AttentionLine = Marked & { kind: "overdue" | "outcome_unknown" | "check_failed"; since?: string };

export type AttemptLine = Marked & { number: number; at?: string | null; outcome: "started" | "sent" | "refused" | "unknown"; code?: string | null; postId?: string | null; url?: string | null;
  /** The provider's own message when it refused the attempt (X's words). */
  message?: string | null };

export type DeliveryLine = Marked & {
  id: string;
  announcementId: string;
  /** The verified, persisted issue Story that owns this email draft; absent for Delivery drafts. */
  workingIssueLineage?: string;
  channel: string;
  accountId: string;
  generation?: number;
  state: string;
  approval?: ReviewLine | null;
  releaseAt?: string | null;
  lockAt?: string | null;
  dueAt?: string | null;
  waitingFor?: string | null;
  nextAttemptAt?: string | null;
  blockedReason?: string | null;
  /** Which announcement rule matched, in plain words (for example "Matched the rule for posts: 4 stars or more."). */
  rule?: string | null;
  /** The edit window in words and a mark (`open` until `until`, `locked` once a version is locked to go, `closed` once the Delivery is no longer live). */
  editing?: Marked & { state: "open" | "locked" | "closed"; until: string | null };
  /** Who saved the newest version of the words, and when; null for a draft with no words yet. */
  lastEditor?: { by: string; owner: "human" | "machine"; version: number; at?: string | null; words: string } | null;
  /** Whether any person has changed the words, in words and a mark. */
  humanTouched?: Marked & { touched: boolean };
  attempts: number;
  lastAttempt?: AttemptLine | null;
  /** Every attempt, oldest first, each with its time and the provider's message when it refused. */
  attemptLog?: AttemptLine[];
  /** What the Delivery cost, in dollars as the ledger holds it and in words; null while nothing was charged. */
  cost?: { amount: string; words: string } | null;
  /** The checks the words passed, in the order they ran. */
  checksPassed?: { name: string; words: string }[];
  resultUrl?: string | null;
  attention: AttentionLine[];
};

/** Only a verified working-issue association merits a second link; keep the ordinary Delivery route. */
export function workingIssueHref(line: Pick<DeliveryLine, "workingIssueLineage">): string | null {
  return line.workingIssueLineage ? `${newsroomHref("announcements", "issue")}?issue=${encodeURIComponent(line.workingIssueLineage)}` : null;
}

/** The one open review flag of an Announcement whose draft was blocked: shown once, however many channels are blocked. */
export type ReviewFlagLine = Marked & { id: string; reason: string; ask?: string | null; raisedAt?: string | null };

export type AnnouncementEntry = {
  id: string;
  kind: string;
  state: string;
  /** What it honestly is: `blocked` when every live Delivery is blocked, otherwise its state (absent from an older site's answer). */
  status?: string;
  statusWords?: string;
  releaseAt: string;
  trigger?: string | null;
  createdBy?: string | null;
  versionLookedAt?: number | null;
  reviewFlag?: ReviewFlagLine | null;
  deliveries: DeliveryLine[];
  /** In the list: the Stories the Announcement is about. */
  stories?: { lineageId: string; title: string; versionLookedAt?: number | null }[];
};

export type AnnouncementsWhere = { story: string; announcements: AnnouncementEntry[] };
export type AnnouncementsRecent = { announcements: AnnouncementEntry[]; overdue: DeliveryLine[]; next: string | null };

type DoorOperation = "announcements_where" | "announcements_recent" | "announcements_account_status" | "announcements_versions" | "announcements_preview" | "announcements_thread_show" | "announcements_learned_rules_show" | "announcements_learned_list";
type DoorResult = {
  announcements_where: AnnouncementsWhere;
  announcements_recent: AnnouncementsRecent;
  announcements_account_status: AnnouncementsAccountStatusResult;
  announcements_versions: AnnouncementsVersionsResult;
  announcements_preview: AnnouncementsPreviewResult;
  announcements_thread_show: AnnouncementsThreadShowResult;
  announcements_learned_rules_show: AnnouncementsLearnedRulesShowResult;
  announcements_learned_list: AnnouncementsLearnedListResult;
};

/** The announcements door: reads only (the list, a Story's lines, and the draft editor's versions and channel preview). The console's own sends GraphQL (`lib/announcements-door-client.ts`); the demo answers from seeded data. */
export type AnnouncementsDoor = <Name extends DoorOperation>(op: Name, input: ImageOperations[Name]["input"]) => Promise<ImageEnvelope<DoorResult[Name]>>;

/** The answer, or the plain sentence of why there is none. */
export async function readDoor<Name extends DoorOperation>(door: AnnouncementsDoor, op: Name, input: ImageOperations[Name]["input"]): Promise<DoorResult[Name]> {
  let envelope: ImageEnvelope<DoorResult[Name]>;
  try {
    envelope = await door(op, input);
  } catch (error) {
    throw new Error(error instanceof Error && error.message ? error.message : "The announcements service did not answer. It may not be on this site yet.");
  }
  if (!envelope.ok) throw new Error(envelope.error.message || "The announcements service did not answer.");
  return envelope.result;
}

/** A channel's name for a person: X, Email, and any other channel with a capital. */
export function channelName(channel: string): string {
  return channel === "x" ? "X" : channel.charAt(0).toUpperCase() + channel.slice(1);
}

const KIND_NAMES: Record<string, string> = { story_published: "Story published", roundup: "Roundup", correction: "Correction" };

export function kindName(kind: string): string {
  return KIND_NAMES[kind] ?? (kind.replace(/_/g, " ").replace(/^./, (letter) => letter.toUpperCase()));
}

/** What a Delivery is waiting for, in words, when it names a time. Empty when it waits for nothing. */
export function waitingWords(line: DeliveryLine, when: (iso: string) => string): string {
  if (line.waitingFor && line.nextAttemptAt) return `Waiting for the ${line.waitingFor} until ${when(line.nextAttemptAt)}`;
  if (line.state === "drafted" || line.state === "ready") {
    if (line.lockAt && line.lockAt !== line.releaseAt) return `Goes ${when(line.releaseAt ?? line.lockAt)}, locks ${when(line.lockAt)}`;
    if (line.releaseAt) return `Goes ${when(line.releaseAt)}`;
  }
  return "";
}

/** The X account ids the site knows by name, each with its handle without the @. Only the connected account has one; any other line keeps its account id. */
export type AccountHandles = Readonly<Record<string, string>>;

/** The handles for these lines: one read of the connected account, and none at all when no line is an X line. A site that cannot answer shows the account ids, as before. */
export async function readAccountHandles(door: AnnouncementsDoor, lines: Pick<DeliveryLine, "channel">[]): Promise<AccountHandles> {
  if (!lines.some((line) => line.channel === "x")) return {};
  try {
    const status = await readDoor(door, "announcements_account_status", {});
    return status.accountId && status.accountHandle ? { [status.accountId]: status.accountHandle.replace(/^@/, "") } : {};
  } catch {
    return {};
  }
}

/** The account as a person knows it: @handle for an X account the site has a name for, otherwise its id. */
export function accountName(line: Pick<DeliveryLine, "channel" | "accountId">, handles: AccountHandles = {}): string {
  const handle = line.channel === "x" ? handles[line.accountId] : undefined;
  return handle ? `@${handle}` : line.accountId;
}

/** "Announced on X by @handle, 13 Nov 09:01 UTC" for a Delivery that went out; null for any other. */
export function announcedWords(line: DeliveryLine, handles: AccountHandles, when: (value: string) => string): string | null {
  const sent = line.state === "sent" ? (line.attemptLog ?? (line.lastAttempt ? [line.lastAttempt] : [])).filter((attempt) => attempt.outcome === "sent" && attempt.at).at(-1) : undefined;
  return sent?.at ? `Announced ${line.channel === "x" ? "on X" : `by ${channelName(line.channel).toLowerCase()}`} ${line.channel === "x" ? "by" : "from"} ${accountName(line, handles)}, ${when(sent.at)}` : null;
}
