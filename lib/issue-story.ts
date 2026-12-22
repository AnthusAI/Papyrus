/**
 * The issue Story's panel model (PPY-2c29e5, PPY-4108ef, PPY-849bf1): what an editor sees beside the Story body of a weekly issue. It mirrors the backend's read of the issue
 * (`announcements/issue_story.py`: the slots with their owner and pin, the records of Stories taken out, what the inserter left out and why). Every state is words and a mark together.
 */
export type EntryOwner = "machine" | "human";
/** Why a Story is not in the issue. `excluded` is a person's removal (it can be restored); the others are the inserter's rules and restore nothing. */
export type LeftOutKind = "excluded" | "below_floor" | "duplicate" | "already_sent" | "retired" | "wrong_type" | "other";

/** `stars`, `why`, `addedBy` and `addedAt` are the demo's; the site's read gives the words, the owner and the pin. */
export type IssueEntry = { story: string; title: string; blurb: string; owner: EntryOwner; pinned: boolean; stars?: number; addedBy?: string; addedAt?: string; why?: string };
export type LeftOut = { story: string; title: string; kind: LeftOutKind; reason: string; by?: string; at?: string };
export type IssueView = {
  title: string;
  version: number;
  /** `draft`: the inserter runs and anyone may edit. `approved`: an admin approved this version for its time; the inserter waits. `sent`: it went (an issue that is a Delivery). */
  status: "draft" | "approved" | "sent";
  approvedBy?: string | null;
  sendsAt?: string | null;
  /** `paused` while the issue's words do not change: it is approved, locked or gone. */
  inserter?: "running" | "paused";
  entries: IssueEntry[];
  leftOut: LeftOut[];
  /** Why the issue last returned to draft, in words. */
  note?: string | null;
};

export type DoorAnswer = { ok: true; view: IssueView } | { ok: false; message: string; code?: string };

/** What the panel asks. A person's actions are each one new Story version naming the version they read; the same operations are the MCP/CLI ones. */
export interface IssueDoor {
  read(): Promise<DoorAnswer>;
  remove(story: string, reason: string): Promise<DoorAnswer>;
  restore(story: string): Promise<DoorAnswer>;
  rewrite(story: string, blurb: string): Promise<DoorAnswer>;
  approve(): Promise<DoorAnswer>;
}

export const KIND_WORDS: Record<LeftOutKind, string> = {
  excluded: "Removed by a person", below_floor: "Under the three-star floor", duplicate: "A duplicate of a Story in the issue", already_sent: "Already sent in an earlier issue",
  retired: "Retired", wrong_type: "Not a type this list carries", other: "Left out by a rule",
};
