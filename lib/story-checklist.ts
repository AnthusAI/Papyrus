import type { KanbanIssue } from "@kanbus/ui";

/** The editorial checklist of one Story (docs/story-procedure.md, "The checklist"). Mirrors src/papyrus_content/story_checklist.py. */
export const STORY_STEP_STATES = ["open", "done", "skipped", "not_applicable"] as const;
export type StoryStepState = (typeof STORY_STEP_STATES)[number];

/** The kind of the Kanbus issue each checklist item is shown as: a sub-task of the Story's card. */
export const STORY_STEP_ISSUE_TYPE = "sub-task";

/** The small summary kept on the Story's current version (`metadata.checklist`), so a board card needs no extra query. */
export interface StoryChecklistSummary {
  templateVersion: number;
  total: number;
  open: number;
  done: number;
  skipped: number;
  not_applicable: number;
  requiredOpen: string[];
}

/** One note left on a step, for context later: who (a person or an agent, by name), when, and the text. Notes only accumulate; newest last. */
export interface StoryStepNote {
  at: string;
  actorKind?: string | null;
  actorLabel?: string | null;
  text: string;
}

/** How many of a step's notes show at once; older ones sit behind "Show earlier notes". */
export const VISIBLE_STEP_NOTES = 3;

/** One checklist step as the panel shows it: the newest version of the step's sub-task Item, with the entry of each version as its history. */
export interface StoryStepRecord {
  /** The step's lineage id (`step-<story>-<key>`): the sub-task Item's `lineageId`. */
  id: string;
  storyLineageId: string;
  stepKey: string;
  stepOrder: number;
  templateVersion: number;
  title?: string | null;
  command?: string | null;
  state: StoryStepState;
  actorKind?: string | null;
  actorLabel?: string | null;
  /** For an agent's change on a person's recorded instruction: the person, and their words. */
  onBehalfOf?: string | null;
  instruction?: string | null;
  changedAt?: string | null;
  reason?: string | null;
  note?: string | null;
  evidence?: string | null;
  /** The Story version the change was made against, and for a skip the kind of change that version was (`text_unchanged`, `picture_only`, `text_edited`). */
  storyVersion?: number | null;
  changeKind?: string | null;
  /** The log of notes people and agents left on the step, newest last. */
  notes: StoryStepNote[];
}

/** The fields of a sub-task Item the panel reads (`listItemsByParentAndOrder`). Every version of every step comes back; the newest version of each is the step. */
export interface SubTaskItemRecord {
  id: string;
  lineageId: string;
  versionNumber: number;
  type: string;
  status: string;
  title?: string | null;
  parentLineageId?: string | null;
  versionCreatedAt?: string | null;
  metadata?: unknown;
}

/** The steps whose done needs a short findings note (the four review lenses, and a translation's `human_review`); mirrors `manual` in src/papyrus_content/newsroom_process.py and TRANSLATION_STEPS in src/papyrus_content/story_checklist.py. */
export const MANUAL_STEP_KEYS: readonly string[] = ["review_people", "human_review", "review_reader_agents", "review_search", "review_social", "concepts", "coverage"];

/** What an editor must give for a change, the same rules the backend enforces (src/papyrus_content/story_checklist.py): a reason to skip or mark not applicable, findings to mark a review done. */
export function stepChangeProblem(stepKey: string, state: StoryStepState, input: { reason?: string; note?: string }): string | null {
  if ((state === "skipped" || state === "not_applicable") && !input.reason?.trim()) return `Say why the step is ${state === "skipped" ? "skipped" : "not applicable"}.`;
  if (state === "done" && MANUAL_STEP_KEYS.includes(stepKey) && !input.note?.trim()) return "Write a short note of what the review found.";
  return null;
}

/** The notes of a step from `metadata.checklist.notes`: the entries that have text, in the order stored (newest last). */
export function storyStepNotes(value: unknown): StoryStepNote[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((entry): StoryStepNote[] => {
    const note = metadataObject(entry);
    const text = typeof note?.text === "string" ? note.text : "";
    return note && text ? [{ at: typeof note.at === "string" ? note.at : "", actorKind: typeof note.actorKind === "string" ? note.actorKind : null, actorLabel: typeof note.actorLabel === "string" ? note.actorLabel : null, text }] : [];
  });
}

/** What a person must give to add a note: some text. */
export function noteProblem(text: string): string | null {
  return text.trim() ? null : "Write the note first.";
}

/** The steps of a Story from its sub-task Items: the newest version of each is the step, in template order. */
export function storyStepsFromItems(items: readonly SubTaskItemRecord[]): StoryStepRecord[] {
  const newest = new Map<string, SubTaskItemRecord>();
  for (const item of items) {
    if (item.type !== STORY_STEP_ISSUE_TYPE) continue;
    const current = newest.get(item.lineageId);
    if (!current || item.versionNumber > current.versionNumber) newest.set(item.lineageId, item);
  }
  return [...newest.values()].map((item): StoryStepRecord => {
    const meta = metadataObject(metadataObject(item.metadata)?.checklist) ?? {};
    const entry = metadataObject(meta.entry) ?? {};
    const text = (value: unknown) => (typeof value === "string" && value ? value : null);
    return {
      id: item.lineageId, storyLineageId: item.parentLineageId ?? "", stepKey: text(meta.stepKey) ?? item.lineageId, stepOrder: count(meta.stepOrder),
      templateVersion: count(meta.templateVersion), title: item.title ?? null, command: text(meta.command), state: item.status as StoryStepState,
      actorKind: text(entry.actorKind), actorLabel: text(entry.actorLabel), onBehalfOf: text(entry.onBehalfOf), instruction: text(entry.instruction), changedAt: text(entry.at) ?? item.versionCreatedAt ?? null,
      reason: text(entry.reason), note: text(entry.note), evidence: text(entry.evidence),
      storyVersion: typeof entry.storyVersion === "number" ? entry.storyVersion : null, changeKind: text(entry.changeKind), notes: storyStepNotes(meta.notes),
    };
  }).sort((a, b) => a.stepOrder - b.stepOrder);
}

/** A state is never shown by colour alone: each has a label and an icon name (a Lucide icon). */
export const STORY_STEP_STATE_PRESENTATION: Record<StoryStepState, { label: string; icon: "Circle" | "CircleCheck" | "SkipForward" | "Ban"; priority: number }> = {
  open: { label: "Open", icon: "Circle", priority: 1 },
  done: { label: "Done", icon: "CircleCheck", priority: 2 },
  skipped: { label: "Skipped", icon: "SkipForward", priority: 3 },
  not_applicable: { label: "Not applicable", icon: "Ban", priority: 4 },
};

function metadataObject(metadata: unknown): Record<string, unknown> | null {
  if (typeof metadata === "string") {
    try { return metadataObject(JSON.parse(metadata)); } catch { return null; }
  }
  return metadata && typeof metadata === "object" && !Array.isArray(metadata) ? (metadata as Record<string, unknown>) : null;
}

function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** The checklist summary a Story's version metadata carries; null for a Story with no checklist yet. */
export function storyChecklistSummary(metadata: unknown): StoryChecklistSummary | null {
  const raw = metadataObject(metadata)?.checklist;
  const summary = metadataObject(raw);
  if (!summary || !count(summary.total)) return null;
  return {
    templateVersion: count(summary.templateVersion), total: count(summary.total), open: count(summary.open), done: count(summary.done),
    skipped: count(summary.skipped), not_applicable: count(summary.not_applicable),
    requiredOpen: Array.isArray(summary.requiredOpen) ? summary.requiredOpen.filter((key): key is string => typeof key === "string") : [],
  };
}

/** What the citation check proves about one cited sentence: `checked` (a recorded check answered this very sentence and its sources) or `unchecked` (no check, or the sentence or a source changed since). */
export type StoryClaimStatus = "checked" | "unchecked";

/** One cited sentence of the draft with its status, and for a checked one the supporting line quoted from each source. Mirrors `claim_statuses` in src/papyrus_content/story_citation_check.py. */
export interface StoryClaim {
  passage: string;
  text: string;
  status: StoryClaimStatus;
  sources: { key: string; label: string; primary: boolean; sourceKind: string | null; quote: string | null }[];
}

/** The per-claim statuses a Story's version metadata carries (`factCheckClaims`); empty for a Story that cites nothing or has no Fact-check step. */
export function storyClaims(metadata: unknown): StoryClaim[] {
  const raw = metadataObject(metadata)?.factCheckClaims;
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((entry): StoryClaim[] => {
    const claim = metadataObject(entry);
    if (!claim || typeof claim.text !== "string" || !claim.text) return [];
    const sources = Array.isArray(claim.sources) ? claim.sources.flatMap((value): StoryClaim["sources"] => {
      const source = metadataObject(value);
      return source && typeof source.label === "string" ? [{ key: typeof source.key === "string" ? source.key : source.label, label: source.label, primary: source.primary === true,
        sourceKind: typeof source.sourceKind === "string" ? source.sourceKind : null, quote: typeof source.quote === "string" ? source.quote : null }] : [];
    }) : [];
    return [{ passage: typeof claim.passage === "string" ? claim.passage : "", text: claim.text, status: claim.status === "checked" ? "checked" : "unchecked", sources }];
  });
}

/** The words above the claim list, for example `2 of 3 claims checked`. */
export function claimsProgressText(claims: readonly StoryClaim[]): string {
  const checked = claims.filter(claim => claim.status === "checked").length;
  return `${checked} of ${claims.length} cited claim${claims.length === 1 ? "" : "s"} checked`;
}

/** The card line, for example `4/9 · 2 skipped`: done and not-applicable steps over all steps, then the skipped count. */
export function checklistProgressText(summary: StoryChecklistSummary): string {
  const answered = summary.done + summary.not_applicable;
  return `${answered}/${summary.total}${summary.skipped ? ` · ${summary.skipped} skipped` : ""}`;
}

/** The full sentence for assistive technology and the tooltip. */
export function checklistProgressLabel(summary: StoryChecklistSummary): string {
  const parts = [`${summary.done} done`, `${summary.not_applicable} not applicable`, `${summary.skipped} skipped`, `${summary.open} open`];
  return `Checklist: ${checklistProgressText(summary)} (${parts.join(", ")})`;
}

/** The words an editor reads for who changed a step and when, for the card's owner line. */
function ownerLine(step: StoryStepRecord): string {
  return stepActorText(step);
}

/**
 * Each stored step as a Kanbus sub-task of the Story's card: type `sub-task`, parent the Story's issue id, status the step state, the actor as assignee, the reason or
 * findings as the excerpt, and a priority that names the state.
 */
export function projectStoryStepIssues(storyIssueId: string, steps: readonly StoryStepRecord[]): (KanbanIssue & { step: StoryStepRecord })[] {
  return [...steps].sort((a, b) => a.stepOrder - b.stepOrder).map(step => ({
    id: `storyStep:${step.id}`, title: step.title || step.stepKey, type: STORY_STEP_ISSUE_TYPE, status: step.state, priority: STORY_STEP_STATE_PRESENTATION[step.state].priority,
    parent: storyIssueId, assignee: ownerLine(step) || undefined, updated_at: step.changedAt || undefined,
    excerpt: step.reason ? `${skipVersionText(step)}${step.reason}` : step.note ? `Findings: ${step.note}` : undefined, step,
  }));
}

const CHANGE_KIND_WORDS: Record<string, string> = { text_unchanged: "text unchanged", picture_only: "picture only", text_edited: "text edited" };

/** What a skip's reason is about: `Skipped on v3 (picture only): `, so a skip carried onto a later version is never read as one about that version. Mirrors `skip_label` in src/papyrus_content/story_checklist.py. */
export function skipVersionText(step: Pick<StoryStepRecord, "state" | "storyVersion" | "changeKind">): string {
  if (step.state !== "skipped" || step.storyVersion == null) return "Reason: ";
  const kind = step.changeKind ? CHANGE_KIND_WORDS[step.changeKind] : undefined;
  return `Skipped on v${step.storyVersion}${kind ? ` (${kind})` : ""}: `;
}

/** The counts of a list of steps: what the backend keeps on the Story, and what the preview fixtures carry. */
export function summarizeStoryChecklist(steps: readonly StoryStepRecord[], requiredKeys: readonly string[], templateVersion: number): StoryChecklistSummary {
  const counted = (state: StoryStepState) => steps.filter(step => step.state === state).length;
  return {
    templateVersion, total: steps.length, open: counted("open"), done: counted("done"), skipped: counted("skipped"), not_applicable: counted("not_applicable"),
    requiredOpen: steps.filter(step => step.state === "open" && requiredKeys.includes(step.stepKey)).map(step => step.stepKey),
  };
}

const STEP_TIME = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });

/** When a step last changed, in UTC so it reads the same for everyone. */
export function formatStepTime(iso: string | null | undefined): string {
  const parsed = iso ? new Date(iso) : null;
  return parsed && !Number.isNaN(parsed.getTime()) ? `${STEP_TIME.format(parsed)} UTC` : "";
}

/** The words that say who changed a step: `Ryan`, `AI (agent)`, `AI (agent, on the instruction of Ryan)` for a delegated change, or `evidence` for a step the records proved. */
export function stepActorText(step: Pick<StoryStepRecord, "actorKind" | "actorLabel" | "onBehalfOf">): string {
  if (!step.actorLabel) return "";
  if (step.actorKind === "system") return step.actorLabel;
  if (step.actorKind !== "agent") return step.actorLabel;
  return step.onBehalfOf ? `${step.actorLabel} (agent, on the instruction of ${step.onBehalfOf})` : `${step.actorLabel} (agent)`;
}

/** One flag of a version's stored check that asks for a decision, and for a dismissed one the reason, who dismissed it and when. */
export interface CopyEditFlag {
  id: string;
  policyId?: string;
  severity?: string;
  status?: string;
  message?: string;
  excerpt?: string;
  reason?: string;
  by?: string;
  actorKind?: string;
  at?: string;
}

export interface CopyEditFlagsResult {
  ok: true;
  lineageId: string;
  versionId: string;
  versionNumber: number;
  /** False while the version has no stored check yet. */
  checked: boolean;
  open: CopyEditFlag[];
  dismissed: CopyEditFlag[];
}

/** Why the copy-edit step cannot close yet, naming the flags still open (the same words `stories procedure show` gives), or null when none is open. */
export function openFlagsSentence(open: readonly CopyEditFlag[]): string | null {
  if (!open.length) return null;
  const names = open.map(flag => flag.policyId || flag.id).join(", ");
  return `${open.length} open ${open.length === 1 ? "flag" : "flags"}: ${names}. The step closes when each is fixed in a new checked version or dismissed with a reason.`;
}

/** A dismissal needs a reason (the server refuses an empty one): said before the request is made. */
export function dismissReasonProblem(reason: string): string | null {
  return reason.trim() ? null : "A dismissal needs a reason.";
}
