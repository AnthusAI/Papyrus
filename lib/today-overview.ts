/** Shapes and wording for Today: what only a person can move, what is due, what ran in one day, what it decided to do nothing about, and what it
 *  cost (PPY-5bcf42, PPY-b6d5ad). src/papyrus_content/today.py and today_attention.py produce them; the words match what `papyrus today` prints. */
import { getNewsroomNavHref } from "./newsroom-nav";

export type TodayOutcome = "acted" | "nothing" | "asked" | "failed" | "unknown";
export type TodayCountKey = TodayOutcome | "notFinished" | "beforeOutcomes";
export type TodayCounts = Record<TodayCountKey, number>;

export type TodayRun = {
  runId: string | null;
  procedureKey: string | null;
  automationId: string | null;
  requestedAt: string | null;
  finishedAt: string | null;
  runStatus: string | null;
  outcome: TodayOutcome | null;
  outcomeReason: string | null;
  /** The outcome in words with its mark, as the command line prints it. */
  outcomeShown: string;
  rung: string | null;
  subjectKind: string | null;
  subjectId: string | null;
  costUsd: number | null;
  error: string | null;
};

export type TodayCosts = { costUsd: number; costKnownRuns: number; costUnknownRuns: number };

export type TodayRow = TodayCosts & {
  key: string;
  kind: "responsibility" | "automation" | "procedure";
  title: string;
  counts: TodayCounts;
  /** Outcome to reason code to how many runs. */
  reasons: Partial<Record<TodayOutcome, Record<string, number>>>;
  automationIds: string[];
  runs: TodayRun[];
};

export type TodayDidNotRun = { automationId: string; title: string; state: "Did not run"; whyCode: "disabled" | "unsupported" | "no_wake"; why: string };

export type TodaySendCounts = Record<"queued" | "sent" | "failed" | "suppressed" | "skipped" | "delivered" | "bounced" | "complained", number>;

/** One email send: an email Delivery of an Announcement released in the day, with the counts Caducus's records add up to. */
export type TodaySend = {
  deliveryId: string;
  announcementId: string;
  kind: string;
  releasedAt: string;
  lists: string[];
  items: number;
  state: string;
  /** Where the send stands as a mark and its words, as the command line prints it. */
  stateShown: string;
  /** The same words without the mark: the page draws its own mark (a Lucide icon). */
  stateWords: string;
  attempts: number;
  lastAttempt: string | null;
  counts: TodaySendCounts;
  countsText: string;
  /** What Caducus charged, a decimal string, or null when nothing was charged. */
  cost: string | null;
};

/** Failed runs that share a cause: one line with how many, the first and last time, and the newest run to open (src/papyrus_content/today_attention.py `failure_groups`). */
export type TodayFailureGroup = {
  title: string;
  procedureKey: string | null;
  reason: string | null;
  /** What the runs said, with the ids that differ from run to run replaced. */
  cause: string;
  count: number;
  firstAt: string | null;
  lastAt: string | null;
  firstLocal: string | null;
  lastLocal: string | null;
  lastRunId: string;
  runIds: string[];
  command: string;
};

/** A record whose due time passed long enough ago that no wake is in flight and that nothing ran for (src/papyrus_content/overdue.py). */
export type TodayOverdue = {
  kind: string;
  id: string;
  dueAt: string;
  waitingFor: string | null;
  /** A hard-review Delivery that ran and is held for a person's release: it did not fail, so it is not "nothing ran". */
  awaitingPerson?: boolean;
  /** The command that releases it, when `awaitingPerson`. */
  approveCommand?: string;
  /** The one flag raised for this record and the time it missed. */
  flagId: string;
  /** The words with their mark, as the command line prints it. */
  shown: string;
};

export type TodayActionKind = "answer" | "open" | "settle" | "acknowledge" | "wake_now" | "stop";

/** The one action beside an item. `available: false` means the operation is not there yet; `note` says what it does, or what does it meanwhile. */
export type TodayAction = {
  kind: TodayActionKind;
  words: string;
  command?: string;
  note?: string | null;
  requestId?: string;
  runId?: string;
  available?: boolean;
};

/** An open review request: a hard gate or a soft review under Waiting for you, a flag under Needs attention. */
export type TodayReview = {
  kind: "review";
  id: string;
  mode: "hard_gate" | "soft_review" | "flag";
  modeWords: string;
  mark: string;
  reason: string;
  ask: string | null;
  subject: { type?: string; id?: string };
  subjectWords: string;
  raisedBy: string | null;
  raisedAt: string | null;
  deadline: string | null;
  /** The deadline in the site's time zone. */
  deadlineLocal: string | null;
  action: TodayAction;
};

/** A Delivery under soft approval that goes at its time on its own unless a person stops it, under "Going out unless you stop it" (src/papyrus_content/today_attention.py `going_out`).
 *  Its one action is Stop: the operation `announcements_withdraw`, which stops what has not gone. */
export type TodayGoingOut = {
  kind: "going_out";
  id: string;
  announcementId: string;
  channel: string;
  accountId: string;
  story: { lineageId: string | null; title: string | null };
  goesAt: string;
  /** When it goes, in the site's time zone. */
  goesLocal: string | null;
  lockAt: string | null;
  lockLocal: string | null;
  mark: string;
  /** For example "X post for Explainable Journalism goes at 12:01 PM unless you stop it". */
  words: string;
  action: TodayAction & { kind: "stop"; deliveryId: string };
};

/** A run on the attention list: Outcome unknown (Settle) or a failure nobody has acknowledged (Acknowledge). */
export type TodayAttentionRun = {
  kind: "run";
  id: string;
  outcome: "unknown" | "failed";
  mark: string;
  words: string;
  reason: string | null;
  title: string;
  automationId: string | null;
  procedureKey: string | null;
  subject: { type?: string; id?: string } | null;
  subjectWords: string | null;
  neededAt: string | null;
  neededLocal: string | null;
  error: string | null;
  action: TodayAction;
};

export type TodayAttentionOverdue = Omit<TodayOverdue, "kind"> & { kind: "overdue"; record: string; dueLocal: string | null; action: TodayAction };

export type TodayAttentionEntry = TodayAttentionRun | TodayAttentionOverdue | TodayReview;

/** One time in the day something happens unless a person acts, in the site's time zone. */
export type TodayDue = {
  kind: "delivery" | "story" | "schedule" | "review";
  what: "lockAt" | "releaseAt" | "nextAttemptAt" | "scheduledPublishAt" | "schedule" | "deadline";
  words: string;
  at: string;
  local: string | null;
  title: string;
  id: string;
  detail: string | null;
};

export type TodayOverview = {
  state: "ready";
  asOf: string;
  day: string;
  timeZone: string;
  /** Where the zone came from: named by the caller, the site's own (publication.timeZone), or none (UTC). */
  timeZoneSource: "requested" | "site" | "none";
  timeZoneNote: string | null;
  start: string;
  end: string;
  waiting: TodayReview[];
  /** Deliveries that go on their own unless a person stops them (absent from an older site's answer). */
  goingOut?: TodayGoingOut[];
  attention: TodayAttentionEntry[];
  /** The failed runs that still need a person, grouped by cause, most repeated first (absent from an older site's answer). */
  failureGroups?: TodayFailureGroup[];
  /** The day's one hygiene line (src/papyrus_content/operations_hygiene.py): clean, or what needs a person (absent from an older site's answer). */
  hygiene?: { state: "clean" | "needs_a_person" | "did_not_run" | "failed" | "switched_off"; words: string; openFlags: number };
  due: TodayDue[];
  overdue: TodayOverdue[];
  rows: TodayRow[];
  didNotRun: TodayDidNotRun[];
  sends: TodaySend[];
  totals: TodayCosts & { runs: number; counts: TodayCounts };
};

export type TodayResult = TodayOverview | { state: "unavailable" } | { error: "forbidden" | "bad_request"; message?: string };

/** Each outcome's words, in the order Today lists them. The mark beside them is a Lucide icon (components/today-view.tsx). */
export const OUTCOME_WORDS: Record<TodayOutcome, string> = {
  acted: "Did it",
  nothing: "Nothing to do",
  asked: "Asked",
  failed: "Failed",
  unknown: "Outcome unknown",
};
export const OTHER_WORDS: Record<"notFinished" | "beforeOutcomes", string> = {
  notFinished: "Not finished yet",
  beforeOutcomes: "Recorded before outcomes",
};
/** The words of each send count, in the order a send lists them. A count of zero is left out; a send with none says so. */
export const SEND_COUNT_WORDS: Record<keyof TodaySendCounts, string> = {
  queued: "Queued", sent: "Sent", failed: "Failed", suppressed: "Suppressed", skipped: "Skipped", delivered: "Delivered", bounced: "Bounced", complained: "Complained",
};
export const SEND_COUNT_ORDER = Object.keys(SEND_COUNT_WORDS) as (keyof TodaySendCounts)[];

export const NO_SEND_COST = "no cost recorded";

export function sendCostText(cost: string | null): string {
  return cost === null ? NO_SEND_COST : dollars(Number(cost));
}

export function sendItemsText(items: number): string {
  return `${items} item${items === 1 ? "" : "s"}`;
}

export const OUTCOME_ORDER: TodayOutcome[] = ["acted", "nothing", "asked", "failed", "unknown"];
export const OTHER_ORDER: ("notFinished" | "beforeOutcomes")[] = ["notFinished", "beforeOutcomes"];

export function countWords(key: TodayCountKey): string {
  return key in OUTCOME_WORDS ? OUTCOME_WORDS[key as TodayOutcome] : OTHER_WORDS[key as "notFinished" | "beforeOutcomes"];
}

export function dollars(value: number): string {
  return value === 0 || value >= 0.01 ? `$${value.toFixed(2)}` : `$${value.toFixed(4)}`;
}

export function runsText(count: number): string {
  return `${count} run${count === 1 ? "" : "s"}`;
}

/** "$0.41", with how many runs recorded no cost when some did not. A run without a recorded cost is never counted as free. */
export function costText(costs: TodayCosts): string {
  const { costKnownRuns: known, costUnknownRuns: unknown } = costs;
  if (!known && !unknown) return "no runs";
  if (!known) return `cost unknown for ${runsText(unknown)}`;
  return unknown ? `${dollars(costs.costUsd)} (cost unknown for ${runsText(unknown)})` : dollars(costs.costUsd);
}

export function reasonsText(reasons: Record<string, number>): string {
  return Object.entries(reasons).sort(([a], [b]) => a.localeCompare(b)).map(([code, count]) => `${count} ${code}`).join(", ");
}

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** "Monday 16 November 2026" for a YYYY-MM-DD day, in English whatever the viewer's locale, and in UTC so no time zone can move it. */
export function dayTitle(day: string): string {
  const date = new Date(`${day}T12:00:00Z`);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || Number.isNaN(date.getTime())) return day;
  return `${WEEKDAYS[date.getUTCDay()]} ${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

/** The Automation page, with one automation's runs open when the line names one. */
export function automationsHref(automationId: string | null, demo?: boolean): string {
  const base = getNewsroomNavHref("/newsroom/administration/automations", demo);
  return automationId ? `${base}${base.includes("?") ? "&" : "?"}automation=${encodeURIComponent(automationId)}` : base;
}

export const REFRESH_MILLISECONDS = 5 * 60 * 1000;

/** A review request opened in the Notification Center, where it is answered. */
export function reviewRequestHref(requestId: string, demo?: boolean): string {
  return getNewsroomNavHref(`/newsroom/needs-me/${encodeURIComponent(requestId)}`, demo);
}

/** What acknowledging or settling a run answered. */
export type AcknowledgeResult =
  | { state: "acknowledged" | "unchanged"; runId: string; changed: boolean; reason: string | null }
  | { state: "refused"; reason: string }
  | { state: "unavailable" }
  | { error: "forbidden" | "bad_request"; message?: string };

/** The overview with one run taken off Needs attention: what the page shows once a run is acknowledged or settled, before the next read. */
export function withoutAttentionRun(overview: TodayOverview, runId: string): TodayOverview {
  return { ...overview, attention: overview.attention.filter((entry) => !(entry.kind === "run" && entry.id === runId)) };
}

/** What stopping a Delivery answered, in words beside a mark: stopped, or refused with why. Nothing was stopped when it was refused. */
export type StopDeliveryOutcome = { state: "stopped"; words: string } | { state: "refused"; words: string };

export function stopRefusedText(code: string, message?: string | null): string {
  if (message) return message;
  if (code === "forbidden" || code === "not_authorized") return "Only editors and admins stop an announcement. Nothing was stopped.";
  if (code === "not_found") return "That announcement is no longer there. Nothing was stopped.";
  return "It could not be stopped right now. Nothing was stopped; try again in a minute.";
}

/** The overview without one Delivery that was stopped: what the page shows once Stop answers, before the next read. */
export function withoutGoingOut(overview: TodayOverview, deliveryId: string): TodayOverview {
  return { ...overview, goingOut: (overview.goingOut ?? []).filter((entry) => entry.id !== deliveryId) };
}

/** What Wake now on an Overdue record answered (the operation `agents_wake_overdue`, src/papyrus_content/overdue.py `wake_now`). */
export type OverdueWakeResult = {
  record: string;
  id: string;
  dueAt: string;
  waitingFor: string | null;
  /** The key of the record's own timer wake: the same key the timer used. */
  wakeKey: string;
  requestedBy: string;
  reason: string;
  shown: string;
};

/** What the page shows after Wake now, in words beside a mark: sent, or refused with why. Nothing was sent when it was refused. */
export type OverdueWakeOutcome = { state: "sent"; words: string } | { state: "refused"; words: string };

export function overdueWakeSentText(result: OverdueWakeResult): string {
  return `Woken now by ${result.requestedBy}. The wake its timer sends went on the site's queue again, with the same key, so it runs once.`;
}

export function overdueWakeRefusedText(code: string, message?: string | null): string {
  if (message) return message;
  if (code === "forbidden" || code === "not_authorized") return "Only editors and admins wake a record now. Nothing was sent.";
  if (code === "human_required") return "This session may not wake it. Nothing was sent.";
  return "The wake could not be sent right now. Nothing was sent; try again in a minute.";
}
