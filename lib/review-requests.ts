/**
 * The Notification Center's model (PPY-1cd261, PPY-ab6a50): review requests, the Cyclotron items that wait for a person,
 * the auto-decided stream, and the words the page says about each. Pure functions only, so the page and its tests share them.
 *
 * Principle (docs/notification-center.md): everything except a hard gate keeps moving if nobody acts. Each entry says in words
 * what happens next without the reader, and only a hard gate says "Waiting for you". One decision vocabulary: Accept or Reject.
 */
import type { ReferenceRecord } from "./category-repository";
import { storyNewsroomPath } from "./story-newsroom-address";
import { getNewsroomNavHref } from "./newsroom-nav";
import { referenceDisplayTitle, referenceLineageId } from "./newsroom-references";
import { normalizeReferenceCurationStatus } from "./reference-policy";
import type { RelevanceDecisionView } from "./relevance-decisions";
import { globalKey } from "./tenant-knowledge-keys";
import type { RatingLinkData } from "./rating-review";

export type ReviewMode = "flag" | "soft_review" | "hard_gate";
export type ReviewState = "open" | "answered" | "timed_out" | "withdrawn";
export const REVIEW_STATES: readonly ReviewState[] = ["open", "answered", "timed_out", "withdrawn"];
export const DECIDED_STATES: readonly ReviewState[] = ["answered", "timed_out", "withdrawn"];
export type ReviewDecision = "approve" | "acknowledge" | "reject" | "feedback";
export type ReviewSteer = "adjust" | "not_this_kind";

/** One idea's answer inside a batch request answered before ideas moved to the Stories board: Accept or Reject, an optional why, and whether the editor called it the wrong kind of story. Kept so those answers still read. */
export type DraftDecision = { choice: "accept" | "reject"; title?: string; why?: string | null; notThisKind?: boolean; by: string; at: string };
export type ReviewAnswer = { decision: ReviewDecision; feedback: string | null; steer: ReviewSteer | null; by: string; at: string; drafts?: (DraftDecision & { id: string })[] };
export type ReviewHistoryEntry = { at: string; event: string; by?: string; note?: string };
/** `rating` is a row of the rating agent's daily review: the suggested stars, the reason and the person's answer (lib/rating-review.ts). */
export type ReviewLink = { label?: string; url?: string; type?: string; id?: string; decision?: DraftDecision; rating?: RatingLinkData };

export type ReviewRequest = {
  id: string;
  subject: { type: string; id: string };
  mode: ReviewMode;
  reason: string;
  ask: string | null;
  raisedBy: string;
  raisedAt: string;
  deadline: string | null;
  state: ReviewState;
  answer: ReviewAnswer | null;
  links: ReviewLink[];
  history: ReviewHistoryEntry[];
  appliedIn: { runId: string; by: string; at: string; note?: string | null } | null;
  updatedAt: string;
};

export const PROCEEDED_WITHOUT_REVIEW = "proceeded without review";
/** Who raises the publish gate's requests (src/papyrus_content/publish_gate.py). */
export const PUBLISH_GATE_RAISER = "publish-gate";

/**
 * What approving a publish-gate request does: publish the version its link names, or take it down for an `rr-unpublish-` request. Null for any other
 * request. The console carries it out after saving the answer, and the site checks the request is about that very version (docs/review-requests.md).
 */
export function publishGateAction(request: Pick<ReviewRequest, "id" | "raisedBy" | "subject" | "links">): { kind: "publish" | "unpublish"; versionId: string } | null {
  if (request.raisedBy !== PUBLISH_GATE_RAISER || request.subject.type !== "story") return null;
  const version = request.links.find((link) => link.type === "story" && typeof link.id === "string" && link.id);
  if (!version?.id) return null;
  return { kind: request.id.startsWith("rr-unpublish-") ? "unpublish" : "publish", versionId: version.id };
}
/** Who raises the adoption gate's requests (src/papyrus_content/automation_adoption.py). */
export const ADOPTION_GATE_RAISER = "adoption-gate";

/**
 * What approving an adoption-gate request does: adopt the automation onto the responsibility its id names (`rr-adopt-<automation>-<responsibility>`), and set the
 * rung the agent asked for, if it asked for one. Null for any other request. The site checks the request is the gate's, approved by a person, and about this adoption.
 */
export function adoptionGateAction(request: Pick<ReviewRequest, "id" | "raisedBy" | "subject" | "links">): { automationId: string; responsibility: string; rung: string | null } | null {
  if (request.raisedBy !== ADOPTION_GATE_RAISER || request.subject.type !== "automation") return null;
  const automationId = request.subject.id;
  const match = request.id.slice("rr-adopt-".length + automationId.length + 1).replace(/-\d+$/, "");
  if (!request.id.toLowerCase().startsWith(`rr-adopt-${automationId.toLowerCase()}-`) || !match) return null;
  const rung = request.links.find((link) => link.type === "adopt-rung" && typeof link.id === "string" && link.id)?.id ?? null;
  return { automationId, responsibility: match, rung };
}
const MAX_HISTORY = 50;

function parseJson<T>(value: unknown, fallback: T): T {
  if (typeof value === "string") {
    try {
      return JSON.parse(value) as T;
    } catch {
      return fallback;
    }
  }
  return value === null || value === undefined ? fallback : (value as T);
}

/** A row from the API (JSON fields arrive as strings) as a request. */
export function normalizeReviewRow(row: Record<string, unknown>): ReviewRequest {
  return {
    id: String(row.id),
    subject: parseJson(row.subject, { type: "unknown", id: "" }),
    mode: row.mode as ReviewMode,
    reason: String(row.reason ?? ""),
    ask: typeof row.ask === "string" ? row.ask : null,
    raisedBy: String(row.raisedBy ?? ""),
    raisedAt: String(row.raisedAt ?? ""),
    deadline: typeof row.deadline === "string" ? row.deadline : null,
    state: row.state as ReviewState,
    answer: parseJson<ReviewAnswer | null>(row.answer, null),
    links: parseJson<ReviewLink[]>(row.links, []),
    history: parseJson<ReviewHistoryEntry[]>(row.history, []),
    appliedIn: parseJson(row.appliedIn, null),
    updatedAt: String(row.updatedAt ?? row.raisedAt ?? ""),
  };
}

// --- the state index (PPY-9b8e59) ------------------------------------------------------------------------
// A soft review's deadline is a follow-up timer on the server (src/papyrus_content/review_deadline_timers.py): the page never times a request out.
// Every request is in one partition of the state index, `review#<state>` with the tenant in front on a shared stack (twin of review_requests.review_state_key).

export const REVIEW_STATE_KEY_PREFIX = "review#";

export function reviewStateKey(state: ReviewState, tenantId?: string | null, environment?: Record<string, string | undefined>): string {
  return globalKey(`${REVIEW_STATE_KEY_PREFIX}${state}`, tenantId, environment);
}

export type AnswerInput = {
  decision: ReviewDecision; feedback?: string | null; steer?: ReviewSteer | null;
};

/** The update for an answer, or an Error saying why it is refused. Applied with the condition state = open. */
export function answerUpdate(request: ReviewRequest, input: AnswerInput, by: string, now: Date): Record<string, unknown> {
  if (request.state !== "open") throw new Error(`This request is ${request.state.replace("_", " ")}${request.state === "timed_out" ? ` (${PROCEEDED_WITHOUT_REVIEW})` : ""} and can no longer be answered.`);
  if (input.decision === "acknowledge" && request.mode !== "flag") throw new Error("Only a flag is acknowledged; approve or reject this one.");
  const feedback = input.feedback?.trim() || null;
  const steer = input.steer ?? null;
  if (input.decision === "feedback" && !feedback && !steer) throw new Error("Write a note, or choose \"Not this kind of thing\".");
  const at = now.toISOString();
  const answer: ReviewAnswer = { decision: input.decision, feedback, steer, by, at };
  const history = [...request.history, { at, event: "answered", by, note: input.decision }].slice(-MAX_HISTORY);
  // An answered request leaves the open partition and has no due time, so its deadline wake (if one is still set) does nothing.
  return { id: request.id, state: "answered", reviewStateKey: reviewStateKey("answered"), dueAt: null, answer: JSON.stringify(answer), updatedAt: at, history: JSON.stringify(history) };
}

/**
 * The update that changes only the note of a request that already has an answer (a hard gate, a stage review, an acknowledged flag).
 * The decision, the steering signal, who answered and when stay as they were. Applied with the condition that the state is unchanged,
 * so it cannot overwrite a request that timed out or was withdrawn in the meantime.
 */
export function answerReasonUpdate(request: ReviewRequest, why: string, editor: string, now: Date): Record<string, unknown> {
  if (!request.answer) throw new Error("This request has no answer yet; answer it first.");
  const at = now.toISOString();
  const answer: ReviewAnswer = { ...request.answer, feedback: why.trim() || null };
  const history = [...request.history, { at, event: "reason_edited", by: editor, note: request.answer.decision }].slice(-MAX_HISTORY);
  return { id: request.id, answer: JSON.stringify(answer), updatedAt: at, history: JSON.stringify(history) };
}

/** A request with a stored update applied in memory, for the demo and the fixtures; the live data API returns the saved row instead. */
export function applyReviewUpdate(request: ReviewRequest, update: Record<string, unknown>): ReviewRequest {
  return {
    ...request,
    ...(typeof update.state === "string" ? { state: update.state as ReviewState } : {}),
    ...(update.answer ? { answer: JSON.parse(String(update.answer)) } : {}),
    ...(update.links ? { links: JSON.parse(String(update.links)) } : {}),
    history: update.history ? JSON.parse(String(update.history)) : request.history,
    updatedAt: String(update.updatedAt ?? request.updatedAt),
  };
}

// --- words ------------------------------------------------------------------------------------------------

export function formatWhen(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return `${date.toISOString().slice(0, 10)} ${date.toISOString().slice(11, 16)} UTC`;
}

export function modeLabel(mode: ReviewMode): string {
  return mode === "hard_gate" ? "Hard gate" : mode === "soft_review" ? "Soft review" : "Flag";
}

/** The raiser of the idea pipeline's batch reviews (src/papyrus_content/ideas/review.py). */
export const IDEA_PIPELINE = "idea-pipeline";

/** A batch of generated story ideas: one soft review per run, whose links are the ideas filed in that run. */
export function isIdeaBatch(request: Pick<ReviewRequest, "mode" | "subject" | "raisedBy">): boolean {
  return request.mode === "soft_review" && request.subject.type === "batch" && request.raisedBy === IDEA_PIPELINE;
}

/** The lineage ids of the ideas (stories at the idea stage) a batch review names. Links to Proposals filed before ideas became stories are not stories and are left out. */
export function ideaIdsOf(request: Pick<ReviewRequest, "links">): string[] {
  return [...new Set(request.links.filter((link) => link.type === "story" && link.id).map((link) => String(link.id)))];
}

/** The Stories board, where the Idea column holds the ideas. */
export function ideasBoardHref(demo = false): string {
  return getNewsroomNavHref("/newsroom/work", demo);
}

export const IDEA_BATCH_HOW = "Move an idea forward to accept it, or move it to Spiked with a reason to decline it.";

/** What happens next without the reader. Only a hard gate says "Waiting for you". */
export function nextText(request: ReviewRequest): string {
  const ideas = isIdeaBatch(request);
  if (request.state === "open") {
    if (request.mode === "hard_gate") return "Waiting for you. Nothing continues until you accept or reject.";
    if (request.mode === "soft_review") {
      if (ideas) return `${IDEA_BATCH_HOW} The ideas stay in the Idea column until someone moves them. Nothing is published.`;
      return request.deadline ? `If nobody answers by ${formatWhen(request.deadline)}, this closes and ${request.raisedBy} carries on without a review.` : "No deadline. Stays open until someone answers it.";
    }
    return "Nothing is waiting on this. It stays here until you acknowledge it.";
  }
  if (request.state === "timed_out") return ideas ? `Closed with no answer on ${formatWhen(request.updatedAt)}. The ideas stay in the Idea column.` : `Proceeded without review on ${formatWhen(request.updatedAt)}.`;
  if (request.state === "withdrawn") return "Withdrawn by the step that raised it.";
  const answer = request.answer;
  return answer ? `${answerWords(answer, request)} by ${answer.by} on ${formatWhen(answer.at)}.` : "Answered.";
}

export function answerWords(answer: ReviewAnswer, request?: Pick<ReviewRequest, "mode">): string {
  if (answer.drafts?.length) {
    const accepted = answer.drafts.filter((draft) => draft.choice === "accept").length;
    const rejected = answer.drafts.length - accepted;
    const noun = (count: number) => `${count} ${count === 1 ? "idea" : "ideas"}`;
    if (!rejected) return `Accepted ${noun(accepted)}`;
    if (!accepted) return `Rejected ${noun(rejected)}`;
    return `Accepted ${noun(accepted)} and rejected ${rejected}`;
  }
  if (answer.decision === "acknowledge") return "Acknowledged";
  if (answer.decision === "approve") return request?.mode === "flag" ? "Acknowledged" : "Accepted";
  if (answer.decision === "reject") return answer.steer === "not_this_kind" ? "Rejected as not this kind of thing" : "Rejected";
  if (answer.steer === "not_this_kind") return "Rejected as not this kind of thing";
  return "Answered with a note";
}

/** "You steered X, applied in run Y": what became of a person's input. */
export function steeringText(request: ReviewRequest): string | null {
  const answer = request.answer;
  if (request.state !== "answered" || !answer || !(answer.feedback || answer.steer || answer.decision === "reject")) return null;
  const said = answer.feedback ? `"${answer.feedback}"` : answerWords(answer).toLowerCase();
  if (request.appliedIn) return `You steered ${said}. Applied in run ${request.appliedIn.runId} on ${formatWhen(request.appliedIn.at)}.`;
  return `You steered ${said}. ${request.raisedBy} has not used it yet; it will on its next run.`;
}

/** What a request is about, in words: a story shows its title (the id when the title is not known), anything else its type and id. */
export function subjectLabel(subject: { type: string; id: string }, titles: Readonly<Record<string, string>> = {}, deleted: ReadonlySet<string> = new Set()): string {
  if (subject.type === "story") return deleted.has(subject.id) ? `story ${subject.id} (story deleted)` : titles[subject.id] ?? `story ${subject.id}`;
  return `${subject.type.replace("_", " ")} ${subject.id}`;
}

export function subjectHref(subject: { type: string; id: string }, demo = false): string | null {
  const id = encodeURIComponent(subject.id);
  if (subject.type === "story") return getNewsroomNavHref(storyNewsroomPath({ lineageId: subject.id }), demo);   // a story subject is its lineage
  if (subject.type === "reference" || subject.type === "cyclotron_decision") return getNewsroomNavHref(`/newsroom/references/${id}`, demo);
  if (subject.type === "automation_run" || subject.type === "automation") return getNewsroomNavHref("/newsroom/administration/automations", demo);
  return null;
}

// --- Cyclotron items ---------------------------------------------------------------------------------------

export type CyclotronEntry = {
  lineageId: string;
  title: string;
  label: string;
  confidence: number | null;
  decidedAt: string | null;
  reviewDetail: string | null;
  reviewedByPerson: boolean;
  href: string;
};

function cyclotronEntry(reference: ReferenceRecord, decision: RelevanceDecisionView, reviewed: ReadonlySet<string>, demo: boolean): CyclotronEntry {
  const lineageId = referenceLineageId(reference);
  return {
    lineageId, title: referenceDisplayTitle(reference), label: decision.label, confidence: decision.confidence,
    decidedAt: decision.decidedAt, reviewDetail: decision.reviewDetail, reviewedByPerson: reviewed.has(lineageId),
    href: getNewsroomNavHref(`/newsroom/references/${encodeURIComponent(lineageId)}`, demo),
  };
}

/** Items the Cyclotron routed to a person (the References tab's own rule: review recommended and still pending). Least confident first. */
export function cyclotronHeldForReview(references: ReferenceRecord[], decisions: ReadonlyMap<string, RelevanceDecisionView>, demo = false): CyclotronEntry[] {
  const entries: CyclotronEntry[] = [];
  for (const reference of references) {
    const decision = decisions.get(referenceLineageId(reference));
    if (decision?.reviewRecommended && normalizeReferenceCurationStatus(reference.curationStatus) === "pending") {
      entries.push(cyclotronEntry(reference, decision, new Set(), demo));
    }
  }
  return entries.sort((a, b) => (a.confidence ?? 1) - (b.confidence ?? 1));
}

/** Recent classifications the Cyclotron made on its own confidence. Read only here; correcting happens on the reference. Newest first. */
export function cyclotronAutoDecided(references: ReferenceRecord[], decisions: ReadonlyMap<string, RelevanceDecisionView>, reviewed: ReadonlySet<string>, demo = false, limit = 20): CyclotronEntry[] {
  const entries: CyclotronEntry[] = [];
  for (const reference of references) {
    const decision = decisions.get(referenceLineageId(reference));
    if (decision && !decision.reviewRecommended) entries.push(cyclotronEntry(reference, decision, reviewed, demo));
  }
  return entries.sort((a, b) => (b.decidedAt ?? "").localeCompare(a.decidedAt ?? "")).slice(0, limit);
}

// --- the page's shape -------------------------------------------------------------------------------------------

export type NotificationSections = {
  hardGates: ReviewRequest[];
  /** Open batches of generated story ideas (decided on the Stories board, in the Idea column). */
  ideaBatches: ReviewRequest[];
  /** Every other open soft review. */
  softReviews: ReviewRequest[];
  flags: ReviewRequest[];
  /** Answered, timed out or withdrawn, newest first: what people said and what became of it. */
  decided: ReviewRequest[];
};

export function sectionReviews(requests: ReviewRequest[]): NotificationSections {
  const open = requests.filter((request) => request.state === "open");
  const byRaised = (a: ReviewRequest, b: ReviewRequest) => a.raisedAt.localeCompare(b.raisedAt);
  // Requests with a deadline first, soonest first; requests with no deadline after them, oldest first.
  const bySoonestDeadline = (a: ReviewRequest, b: ReviewRequest) => (a.deadline && b.deadline ? a.deadline.localeCompare(b.deadline) : a.deadline ? -1 : b.deadline ? 1 : byRaised(a, b));
  const soft = open.filter((request) => request.mode === "soft_review");
  return {
    hardGates: open.filter((request) => request.mode === "hard_gate").sort(byRaised),
    ideaBatches: soft.filter(isIdeaBatch).sort(bySoonestDeadline),
    softReviews: soft.filter((request) => !isIdeaBatch(request)).sort(bySoonestDeadline),
    flags: open.filter((request) => request.mode === "flag").sort((a, b) => b.raisedAt.localeCompare(a.raisedAt)),
    decided: requests.filter((request) => request.state !== "open").sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)),
  };
}

export type NotificationSummary = { waiting: number; ideas: number; otherReviews: number; decidedBySystem: number; unread: number };

/**
 * "N waiting for you · N ideas to review · N other reviews open · N recently decided by the system".
 * Waiting = hard gates plus Cyclotron items held for review (both stay put until a person acts). `ideasInColumn` is the number of ideas in open
 * batches that are still in the Idea column; without it, every idea the open batches name.
 */
export function summarize(sections: NotificationSections, held: CyclotronEntry[], autoDecided: CyclotronEntry[], unread: number, ideasInColumn?: number): NotificationSummary {
  const ideas = ideasInColumn ?? sections.ideaBatches.reduce((total, request) => total + ideaIdsOf(request).length, 0);
  return { waiting: sections.hardGates.length + held.length, ideas, otherReviews: sections.softReviews.length, decidedBySystem: autoDecided.length, unread };
}

export function summaryText(summary: NotificationSummary): string {
  return `${summary.waiting} waiting for you · ${summary.ideas} ${summary.ideas === 1 ? "idea" : "ideas"} to review · ${summary.otherReviews} other ${summary.otherReviews === 1 ? "review" : "reviews"} open · ${summary.decidedBySystem} recently decided by the system`;
}

export function isUnread(request: ReviewRequest, readIds: ReadonlySet<string>): boolean {
  return !readIds.has(request.id);
}
