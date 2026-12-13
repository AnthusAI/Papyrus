/** Shapes and wording for the newsroom Monitoring page. The function in src/papyrus_content/monitoring_view.py produces them. */
import { getNewsroomNavHref } from "./newsroom-nav";

export type MonitoringDeliveryState = "delivered" | "failed" | "pending" | "not_applicable" | null;

export type MonitoringRelevance = {
  publicationId: string;
  site: string | null;
  relevant: boolean | null;
  label: string | null;
  confidence: number | null;
  delivery: {
    state: MonitoringDeliveryState;
    referenceId?: string | null;
    referenceLineageId?: string | null;
    deliveredAt?: string | null;
    error?: string | null;
    attempts?: number | null;
  };
};

export type MonitoringItem = {
  monitorId?: string;
  sourceId: string;
  revision: number;
  title: string;
  url: string | null;
  discussionUrl: string | null;
  observedAt: string | null;
  routing: string;
  routingNote: string | null;
  decidedAt: string | null;
  relevance: MonitoringRelevance[];
};

export type MonitoringEmailSummary = {
  receiptId: string; observedAt: string | null; status: string; subject: string | null;
  envelopeSender: string | null; headerFrom: string | null; warnings: string[];
  verdicts: Record<string, string>; linkCount: number; processedCount: number; unresolvedLinkCount: number;
  reviewRequired: boolean; errorCode: string | null; quarantine: EmailQuarantine | null;
  /** Present when the same email was received more than once: one item, every copy listed. One decision covers all copies. */
  group?: EmailCopyGroup;
};
export type EmailCopyGroup = {
  fingerprint: string; count: number;
  copies: { receiptId: string; observedAt: string | null; status: string; linkCount: number; processedCount: number; quarantine: EmailQuarantine | null }[];
};

/** Where a held email submission stands. `null` means it never needed review. */
export type EmailQuarantineState =
  | "quarantined" | "release_requested" | "released" | "discard_requested" | "discarded"
  | "expired" | "decision_failed" | "release_failed";
export type EmailQuarantine = {
  state: EmailQuarantineState;
  decision: { action: "accept" | "reject"; by: string; at: string | null; reason: string; viaGroup?: boolean } | null;
  failure: string | null;
};
export type EmailDecisionResult =
  | { ok: true; already: boolean; quarantine: EmailQuarantine }
  | { error: "forbidden" | "bad_request" | "already_decided" | "not_quarantined" | "expired"; quarantine?: EmailQuarantine }
  | { state: "unavailable" | "not_configured" };

export const QUARANTINE_LABELS: Record<EmailQuarantineState, string> = {
  quarantined: "Held for review",
  release_requested: "Accepted, being queued",
  released: "Accepted",
  discard_requested: "Rejected, being closed",
  discarded: "Rejected",
  expired: "Expired",
  decision_failed: "Decision could not be applied",
  release_failed: "Accepted, retrying",
};

/** Links and import are available only once a message is accepted (or never needed review). */
export function emailSubmissionAccepted(quarantine: EmailQuarantine | null): boolean {
  return quarantine === null || quarantine.state === "released";
}

export type MonitoringEmailDetails = {
  submission: MonitoringEmailSummary & { corpusId: string | null }; safeBodyText: string;
  candidateLinks: { url: string; title: string; resolutionStatus?: "unresolved" }[]; sourceMaterialIsUntrusted: true;
} | { error: "forbidden" | "bad_request" } | { state: "unavailable" | "not_configured" };

export type MonitoringEmailArticleResolution = {
  url: string; title: string; resolved: true;
  /** Present when the original link could not be followed and the destination was found by searching the headline. */
  foundVia?: "search"; search?: { query: string; matchScore: number; provider: string; matchedTitle?: string };
} | { error: "forbidden" | "bad_request" | "not_resolvable" | "resolution_failed"; reason?: string } | { state: "unavailable" };

export type EmailReferenceImportItem = { candidateIndex: number; source_uri: string };
export type EmailReferenceImportOutcome = {
  imported: number; references: { id: string; lineageId: string; curationStatus: string }[]; error?: string;
};

/** Split a complete editor selection into API work batches; the batch size is not a total link limit. */
export function emailReferenceBatches<T>(items: T[], batchSize = 20): T[][] {
  if (!Number.isSafeInteger(batchSize) || batchSize < 1) throw new Error("batchSize must be a positive integer");
  const batches: T[][] = [];
  for (let offset = 0; offset < items.length; offset += batchSize) {
    batches.push(items.slice(offset, offset + batchSize));
  }
  return batches;
}

/** Async email actions may only update the receipt that is still open. */
export function isCurrentEmailSubmissionAction(activeReceiptId: string | null, actionReceiptId: string): boolean {
  return activeReceiptId === actionReceiptId;
}

export function beginEmailSubmissionAction(inFlight: Set<string>, actionKey: string): boolean {
  if (inFlight.has(actionKey)) return false;
  inFlight.add(actionKey);
  return true;
}

export function endEmailSubmissionAction(inFlight: Set<string>, actionKey: string): void {
  inFlight.delete(actionKey);
}

export type MonitoringRun = {
  runId: string;
  startedAt: string;
  status: string;
  new: number;
  revised: number;
  unchanged: number;
  itemCount: number | null;
  errorCount: number;
  errors: (string | null)[];
};

export type MonitoringRouterRun = {
  runId: string;
  startedAt: string;
  mode: string;
  status: string;
  stoppedBy: string | null;
  waitingForClassifier?: string[];
  counts: Record<string, number>;
  errorCount: number;
};

export type MonitoringFeed = {
  id: string;
  sourceUrl: string | null;
  intervalSeconds: number | null;
  enabled: boolean;
  lastStatus: string | null;
  lastFinishedAt: string | null;
  nextDueAt: string | null;
};

/** The lists on the page that are paged. Page sizes are the server's; there is no total. */
export type MonitoringListName = "runs" | "routerRuns" | "items" | "emailSubmissions";
export type MonitoringCursors = Partial<Record<MonitoringListName, string | null>>;
export type MonitoringListRows = {
  runs: MonitoringRun; routerRuns: MonitoringRouterRun; items: MonitoringItem; emailSubmissions: MonitoringEmailSummary;
};
/** One more page of one list. `cursor` is null when the list has ended. */
export type MonitoringPage<L extends MonitoringListName = MonitoringListName> =
  | { list: L; rows: MonitoringListRows[L][]; cursor: string | null; hiddenNotRelevant?: number }
  | { error: "forbidden" | "bad_request" } | { state: "unavailable" | "not_configured" };

/**
 * One publication's automatic-acceptance status, as the Monitoring view serves it (src/papyrus_content/auto_accept_status.py `status_view`). `summary` is
 * the server's own plain sentence (the bar, what would move it, the wait, what was accepted); the numbers beside it are the same facts. Only `active` has them.
 */
export type MonitoringAutoAccept = {
  monitorId: string;
  publicationId: string;
  state: "active" | "waiting" | "off" | "rule";
  summary: string;
  checkedAt?: string | null;
  since?: string | null;
  votes?: number;
  bar?: number;
  startBar?: number;
  floorBar?: number;
  halfLifeVotes?: number;
  latencyQuantile?: number;
  /** The learned wait in seconds; null while no editor has voted. */
  delaySeconds?: number | null;
  candidates?: number;
  accepted?: number;
  acceptedTotal?: number;
  trackedSince?: string | null;
  olderPending?: number;
  unclassifiedVotes?: number;
  next?: { target: number; atVotes: number; moreVotes: number } | { floor: number };
};

const AUTO_ACCEPT_STATE_WORDS: Record<MonitoringAutoAccept["state"], string> = {
  active: "Sliding scale running",
  waiting: "Not run yet",
  off: "Turned off",
  rule: "Fixed rule, no bar",
};

export function autoAcceptStateLabel(state: MonitoringAutoAccept["state"]): string {
  return AUTO_ACCEPT_STATE_WORDS[state] ?? state;
}

/** A learned wait in days, or hours under a day; null while no editor has voted. */
export function autoAcceptWaitText(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "None yet: no editor has voted";
  const days = seconds / 86400;
  return days >= 1 ? `${days.toFixed(1)} days` : `${(seconds / 3600).toFixed(1)} hours`;
}

export type MonitoringOverview = {
  state: "ready" | "empty";
  asOf: string;
  notice?: "publication_not_routed";
  scope: { mode: "publication" | "all"; publicationId: string | null; site: string | null; canViewAll: boolean };
  feeds: MonitoringFeed[];
  runs: MonitoringRun[];
  routerRuns: MonitoringRouterRun[];
  router: { mode: string; feedback: boolean; enabled: boolean } | null;
  usage: {
    day: string;
    decisionsToday: number;
    decisionsTotal: number;
    historyComplete: boolean;
  } | null;
  items: MonitoringItem[];
  /** Monitors that do not route to this site: named only, with no items. */
  otherMonitors?: string[];
  emailSubmissions?: MonitoringEmailSummary[];
  hiddenNotRelevant: number;
  /** Automatic acceptance of each routed publication: the bar now, the votes behind it and what would move it. Absent from an older view. */
  autoAccept?: MonitoringAutoAccept[];
  /** Where each list continues; null or missing when it has no more rows. */
  cursors?: MonitoringCursors;
};

export type MonitoringResult =
  | MonitoringOverview
  | { state: "not_configured" }
  | { state: "unavailable" }
  | { error: "forbidden" | "bad_request" };

const ROUTING_WORDS: Record<string, string> = {
  collected: "Collected, waiting for the router",
  "dry-run-validated": "Checked in a dry run, not sent",
  decided: "Judged, delivery not finished",
  routed: "Routed",
  refused: "Refused by the shared Cyclotron",
  uncertain: "Uncertain, needs a person",
  error: "Error",
};

export function routingLabel(routing: string): string {
  return ROUTING_WORDS[routing] ?? routing;
}

/** Fixed-format UTC time so the page reads the same everywhere. */
export function formatUtc(iso: string | null | undefined): string {
  if (!iso) return "never";
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(iso);
  return match ? `${match[1]} ${match[2]} UTC` : iso;
}

export function confidenceText(confidence: number | null): string {
  return confidence === null ? "confidence not reported" : `${Math.round(confidence * 100)}% confidence`;
}

export function everyText(seconds: number | null): string {
  if (!seconds) return "on a schedule";
  return seconds % 3600 === 0 ? `every ${seconds / 3600} h` : seconds % 60 === 0 ? `every ${seconds / 60} min` : `every ${seconds} s`;
}

export function referenceHref(lineageId: string, demo?: boolean): string {
  return getNewsroomNavHref(`/newsroom/references/${encodeURIComponent(lineageId)}`, demo);
}

export function describeRelevance(entry: MonitoringRelevance): string {
  if (entry.relevant === null) return "Not judged yet";
  return entry.relevant ? "Relevant" : "Not relevant";
}

export function describeDelivery(entry: MonitoringRelevance): string {
  switch (entry.delivery.state) {
    case "delivered": return "In the References queue";
    case "failed": return "Not in the References queue: delivery failed";
    case "pending": return "Not in the References queue yet";
    case "not_applicable": return "Nothing to deliver";
    default: return "";
  }
}
