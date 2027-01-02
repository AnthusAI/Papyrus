import type { AssignmentRecord, MessageRecord, ReferenceRecord, SemanticRelationRecord } from "./category-repository";
import { storyNewsroomPath } from "./story-newsroom-address";
import { SHADOW_AGREEMENT_SCHEMA, type ShadowAgreement } from "./cyclotron-suggestions";
import type { EditableArticle } from "./newsroom-articles";
import type { MediaAssetRecord } from "./newsroom-media";
import type { ResearchAssignmentPlan } from "./assign-research";
import type { ResearchPacketView } from "./research-packet";
import { EMPTY_STORY_REPORTING_TRAIL, type ReferenceStory, type StoryReportingTrail, type TrailAgentNote, type TrailAssignment, type TrailReference, type TrailThread, type TrailVersion } from "./story-reporting-trail";
import { contentItemHeadStageKey, contentItemStageKeys, type ContentItemVersionRecord } from "./content-item-lifecycle";
import { getContentItemStageDefinitions } from "./site-brand";
import { noteProblem, stepChangeProblem, summarizeStoryChecklist, type CopyEditFlag, type CopyEditFlagsResult, type StoryStepNote, type StoryStepRecord } from "./story-checklist";
import { localPreviewStoryFixture } from "./local-preview-story-fixture";
import { LOCAL_PREVIEW_TENANTS, getLocalPreviewTenantId } from "./local-preview-tenant";
import { resolveWallTime, wallTimeOf, type ScheduleFields } from "./story-schedule";
import type { PublishedStoryRow } from "./story-schedule-query";

const SEED_TIMESTAMP_BASE = Date.parse("2026-10-01T12:00:00.000Z");
const ONE_HOUR_IN_MILLISECONDS = 60 * 60 * 1000;

const SEED_CONTENT_ITEM_HEADLINES_BY_POSITION_FOR_TENANT_ZERO: readonly (readonly string[])[] = [
  ["Three sources confirm the zoning reversal", "Reporting packet: school board redistricting"],
  ["Draft in progress: the last ferry crossing", "Draft in progress: neighborhood bakery profile"],
  ["Illustration brief: flooded streets, aerial view", "Illustration brief: the market at dawn"],
  ["Layout pass: front page lead and rail", "Layout pass: the Saturday supplement"],
  ["Published: harbor safety review", "Published: the lighthouse keepers' archive"],
  ["Held for the winter issue: the lighthouse keepers' archive", "Evergreen: how the harbor dredging works"],
  ["Spiked: the unconfirmed council rumor", "Spiked: the recycled press release"],
];

const SEED_CONTENT_ITEM_HEADLINES_BY_POSITION_FOR_TENANT_ONE: readonly (readonly string[])[] = [
  ["Field note: spore dispersal on a damp morning", "Field note: the dung beetle census"],
  ["Draft in progress: why fungi throw their caps", "Draft in progress: the compost experiment"],
  ["Illustration brief: a cap in flight, close up", "Illustration brief: the mycelium network"],
  ["Layout pass: the monthly field guide", "Layout pass: the reader mailbag"],
  ["Published: a season of mushroom sightings", "Published: how the forest floor recycles"],
  ["Held for spring: the truffle hunt", "Evergreen: a beginner's guide to identification"],
  ["Spiked: the unverified foraging claim", "Spiked: the duplicate field report"],
];

const SEED_CONTENT_ITEM_HEADLINES_BY_TENANT = [SEED_CONTENT_ITEM_HEADLINES_BY_POSITION_FOR_TENANT_ZERO, SEED_CONTENT_ITEM_HEADLINES_BY_POSITION_FOR_TENANT_ONE] as const;

function headlinesForSelectedTenant(): readonly (readonly string[])[] {
  const tenantId = getLocalPreviewTenantId();
  const tenant = LOCAL_PREVIEW_TENANTS.find(candidate => candidate.accountId === tenantId) ?? LOCAL_PREVIEW_TENANTS[0];
  return SEED_CONTENT_ITEM_HEADLINES_BY_TENANT[tenant.fixtureHeadlineSet] ?? SEED_CONTENT_ITEM_HEADLINES_BY_TENANT[0];
}

function isoTimestampHoursBeforeBase(hours: number): string {
  return new Date(SEED_TIMESTAMP_BASE - hours * ONE_HOUR_IN_MILLISECONDS).toISOString();
}

function slugFromHeadline(headline: string): string {
  return headline.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}

/** Sample ratings the preview Stories already carry (a Story's private 1-5 stars), so the board, the drawer and the editor show some. */
/** The rating agent's suggestion on one unrated sample Story (PPY-e61642): shown under its rating in the editor until a person decides. */
const PREVIEW_STORY_SUGGESTIONS: Readonly<Record<string, { stars: number; by: string }>> = {
  "preview-item-lineage-review-1": { stars: 4, by: "agent:rate" },
};

const PREVIEW_STORY_STARS: Readonly<Record<string, number>> = {
  "review-0": 4,
  "published-0": 5,
  "idea-1": 2,
};

/** The template, as the preview shows it: the live steps of the Story procedure (src/papyrus_content/newsroom_process.py), in order. */
export const PREVIEW_CHECKLIST_TEMPLATE: readonly { key: string; title: string; command: string; required: boolean }[] = [
  { key: "coverage", title: "Check existing coverage", command: "papyrus stories coverage --story {story}", required: false },
  { key: "choose", title: "Choose the idea", command: "papyrus ideas choose-for-sections --section <section>", required: true },
  { key: "direction", title: "Give the research direction", command: "papyrus stories assign-research {story} --body-file direction.md", required: true },
  { key: "research", title: "Research the Story", command: "papyrus assignments research-multi <assignment id>", required: true },
  { key: "outline", title: "Write the outline after the research", command: "papyrus stories write-outline --story {story}", required: true },
  { key: "draft", title: "Write the draft", command: "papyrus stories write-draft --story {story}", required: true },
  { key: "copy_edit", title: "Copy-edit the draft", command: "papyrus guidelines versions check <current version id>", required: true },
  { key: "illustration", title: "Illustrate", command: "papyrus stories save-revision-from-files {story} --version-id <version-id> --body-file draft.md --images ./pictures", required: true },
  { key: "fact_check", title: "Fact-check the draft", command: "papyrus stories citations worklist {story}", required: true },
  { key: "review_people", title: "Reviewed for readers", command: "papyrus stories steps complete {story} --step review_people --state done --note <findings>", required: true },
  { key: "review_reader_agents", title: "Reviewed for AI reader agents", command: "papyrus stories steps complete {story} --step review_reader_agents --state done --note <findings>", required: true },
  { key: "review_search", title: "Reviewed for search", command: "papyrus stories steps complete {story} --step review_search --state done --note <findings>", required: true },
  { key: "review_social", title: "Reviewed for social previews", command: "papyrus stories steps complete {story} --step review_social --state done --note <findings>", required: true },
  { key: "concepts", title: "Associate with relevant Concepts", command: "papyrus stories concepts link {story} --concept \"Name\" --note <why>", required: true },
  { key: "related_content", title: "Add related associations", command: "papyrus stories links suggest {story}", required: true },
  { key: "rated", title: "Rate the Story", command: "papyrus stories set-rating {story} --version-id <version-id> --revision <revision> --stars <1-5>", required: true },
  { key: "publish", title: "Publish the Story", command: "papyrus stories publish --id <item id>", required: false },
];
/** The preview steps whose done needs a findings note: what the stored `manual` flag says on a real step (the template's `manual` in src/papyrus_content/newsroom_process.py). */
const PREVIEW_MANUAL_STEPS: ReadonlySet<string> = new Set(["review_people", "review_reader_agents", "review_search", "review_social", "concepts", "coverage"]);
/** Mirrors TEMPLATE_VERSION in src/papyrus_content/newsroom_process.py; scripts/test-story-checklist.ts checks the two agree. */
export const PREVIEW_CHECKLIST_TEMPLATE_VERSION = 10;
const PREVIEW_CHECKLIST_EVIDENCE_SOURCES: Record<string, string> = {
  choose: "the Story's stage", direction: "the research direction", research: "the research packet", outline: "the outline", draft: "the draft version",
  fact_check: "the citation check", copy_edit: "the copy-edit check", illustration: "the approved cover", rated: "the editor's star rating", publish: "publishing",
};

/** Notes the preview steps already carry, so the panel shows an open, a closed and a crowded step: the log is newest last. */
function previewNotesFor(lineageId: string, key: string): StoryStepNote[] {
  if (lineageId !== "preview-item-lineage-review-0") return [];
  if (key === "review_people") return [
    { at: "2026-10-01T05:30:00.000Z", actorKind: "agent", actorLabel: "AI", text: "Headline and dek agree with the opening paragraph." },
    { at: "2026-10-01T06:10:00.000Z", actorKind: "person", actorLabel: "Preview editor", text: "The second section is long. Leave it for now, but trim it if the Story runs again.\nThe quotation in the fourth paragraph needs its source named." },
    { at: "2026-10-01T07:45:00.000Z", actorKind: "person", actorLabel: "Sierra", text: "Correction to the note above: the quotation is already sourced in the footer." },
    { at: "2026-10-01T09:00:00.000Z", actorKind: "agent", actorLabel: "AI", text: "Checked the footer: the source is named there." },
  ];
  if (key === "outline") return [{ at: "2026-10-01T08:20:00.000Z", actorKind: "person", actorLabel: "Preview editor", text: "Skipped on purpose: this Story came from a single Reference." }];
  if (key === "review_search") return [{ at: "2026-10-01T09:30:00.000Z", actorKind: "person", actorLabel: "Sierra", text: "Waiting on the section editor to choose the final headline." }];
  return [];
}

/** How far each preview Story's checklist has got, so a card and a panel show open, done, skipped and not-applicable steps. */
function previewChecklistFor(stageKey: string, headlineIndex: number, lineageId: string): StoryStepRecord[] {
  const stageOrder = ["idea", "reporting", "review", "published"];
  const reached = Math.max(0, stageOrder.indexOf(stageKey));
  const doneBy = (key: string): number => ({ coverage: 1, choose: 1, direction: 1, research: 2, outline: 2, draft: 2, copy_edit: 2, illustration: 2, fact_check: 3, concepts: 3, related_content: 3, rated: 3, publish: 3 } as Record<string, number>)[key] ?? 99;
  return PREVIEW_CHECKLIST_TEMPLATE.filter((entry) => entry.key !== "coverage" || stageKey === "idea").map((entry, index): StoryStepRecord => {   // the coverage step is about the pitch: only a Story at the idea stage has it
    const base = {
      id: `step-${lineageId}-${entry.key}`, storyLineageId: lineageId, stepKey: entry.key, stepOrder: index, templateVersion: PREVIEW_CHECKLIST_TEMPLATE_VERSION,
      title: entry.title, command: entry.command.replace("{story}", lineageId), state: "open" as const, notes: previewNotesFor(lineageId, entry.key), manual: PREVIEW_MANUAL_STEPS.has(entry.key),
    };
    const changedAt = isoTimestampHoursBeforeBase(index + 1);
    if (stageKey === "published" && entry.key.startsWith("review_")) {
      return entry.key === "review_social"
        ? { ...base, state: "not_applicable", actorKind: "person", actorLabel: "Preview editor", changedAt, reason: "This Story has no image to preview." }
        : { ...base, state: "done", actorKind: "agent", actorLabel: "Reviewing agent", changedAt, note: "Read as a reader would: the headline, deck and first paragraph hold up." };
    }
    if (entry.key === "outline" && reached >= 2 && headlineIndex === 0) {
      return { ...base, state: "skipped", actorKind: "person", actorLabel: "Preview editor", changedAt, reason: "The editor wrote the draft straight from the reporting notes." };
    }
    if (entry.key === "review_people" && reached === 2 && headlineIndex === 0) {
      return { ...base, state: "done", actorKind: "person", actorLabel: "Preview editor", changedAt, note: "Reads clearly; the second section is long but earns its length." };
    }
    if (reached >= doneBy(entry.key) && !entry.key.startsWith("review_")) {
      return { ...base, state: "done", actorKind: "system", actorLabel: `Automatically, from ${PREVIEW_CHECKLIST_EVIDENCE_SOURCES[entry.key] ?? "the records"}`, changedAt, evidence: `Preview record for ${entry.key}` };
    }
    return base;
  });
}

/** Changes made in the preview (the panel's buttons): the preview has no backend, so a Story's steps are kept here once one is changed. */
const previewChecklistChanges = new Map<string, StoryStepRecord[]>();

function previewChecklistOf(lineageId: string): StoryStepRecord[] {
  const changed = previewChecklistChanges.get(lineageId);
  if (changed) return changed;
  const fixtureStory = localPreviewStoryFixture()?.stories.find(story => story.lineageId === lineageId);
  if (fixtureStory) return previewChecklistFor(fixtureStory.stage, 1, lineageId);
  const match = /^preview-item-lineage-(.+)-(\d+)$/.exec(lineageId.split("--")[0]);   // a sample localization (`{original}--{language}`) has its original's checklist
  return match ? previewChecklistFor(match[1], Number(match[2]), lineageId) : [];
}

/** The checklist steps of a preview Story (the index read the panel makes against the real backend). */
export function createLocalPreviewStoryChecklist(lineageId: string): StoryStepRecord[] {
  return previewChecklistOf(lineageId).map(step => ({ ...step }));
}

/** What the backend does for `setStoryStep`, for the preview: the same rules, the change recorded as the preview editor. */
export function setLocalPreviewStoryStep(lineageId: string, stepKey: string, state: StoryStepRecord["state"], input: { reason?: string; note?: string }): void {
  const steps = previewChecklistOf(lineageId);
  const problem = stepChangeProblem(steps.find(step => step.stepKey === stepKey)?.manual, state, input);
  if (problem) throw new Error(problem);
  if (!steps.some(step => step.stepKey === stepKey)) throw new Error(`Unknown step ${stepKey}.`);
  previewChecklistChanges.set(lineageId, steps.map(step => step.stepKey !== stepKey ? step : {
    ...step, state, actorKind: "person", actorLabel: "Preview editor", changedAt: new Date().toISOString(),
    reason: state === "skipped" || state === "not_applicable" ? input.reason?.trim() ?? null : null, note: input.note?.trim() || null, evidence: null,
  }));
}

/** What the backend does for a note, for the preview: appended to the step's log, as the preview editor, whatever the step's state. */
export function addLocalPreviewStoryStepNote(lineageId: string, stepKey: string, text: string): void {
  const problem = noteProblem(text);
  if (problem) throw new Error(problem);
  const steps = previewChecklistOf(lineageId);
  if (!steps.some(step => step.stepKey === stepKey)) throw new Error(`Unknown step ${stepKey}.`);
  previewChecklistChanges.set(lineageId, steps.map(step => step.stepKey !== stepKey ? step : {
    ...step, notes: [...step.notes, { at: new Date().toISOString(), actorKind: "person", actorLabel: "Preview editor", text: text.trim() }],
  }));
}

/** The flags the preview's copy-edit step waits on: two that ask for a decision and one already dismissed; a dismissal made in the preview moves a flag to the second list. */
const PREVIEW_COPY_EDIT_FLAGS: CopyEditFlag[] = [
  { id: "flag-1", policyId: "no-hype", severity: "warn", status: "violation", message: "Hype wording; say what the product does.", excerpt: "a game-changing new way to publish" },
  { id: "flag-2", policyId: "claims-need-sources", severity: "error", status: "review", message: "A figure with no source named.", excerpt: "more than 80 percent of newsrooms" },
  { id: "flag-3", policyId: "plain-numbers", severity: "warn", status: "violation", message: "Spell out numbers under ten.", excerpt: "3 editors", reason: "A product name, quoted as written.", by: "Preview editor", actorKind: "person", at: "2026-10-01T09:30:00.000Z" },
];
const previewDismissed = new Map<string, Map<string, CopyEditFlag>>();

export function localPreviewCopyEditFlags(lineageId: string): CopyEditFlagsResult {
  if (!previewChecklistOf(lineageId).length) throw new Error(`No story found for lineage ${lineageId}.`);
  const made = previewDismissed.get(lineageId) ?? new Map<string, CopyEditFlag>();
  const dismissed = PREVIEW_COPY_EDIT_FLAGS.flatMap((flag) => (flag.reason ? [flag] : made.has(flag.id) ? [made.get(flag.id) as CopyEditFlag] : []));
  return { ok: true, lineageId, versionId: `${lineageId}-v3`, versionNumber: 3, checked: true, open: PREVIEW_COPY_EDIT_FLAGS.filter((flag) => !flag.reason && !made.has(flag.id)), dismissed };
}

/** What the backend does for `dismissFinding`, for the preview: a reason is required, and the dismissal is recorded as the preview editor. */
export function dismissLocalPreviewFlag(lineageId: string, findingId: string, reason: string): void {
  const flags = localPreviewCopyEditFlags(lineageId);
  const flag = flags.open.find((candidate) => candidate.id === findingId);
  if (!reason.trim()) throw new Error("A dismissal needs a reason: say why the text is right as it stands.");
  if (!flag) throw new Error(`No open flag ${findingId} in the stored check.`);
  const made = previewDismissed.get(lineageId) ?? new Map<string, CopyEditFlag>();
  made.set(findingId, { ...flag, reason: reason.trim(), by: "Preview editor", actorKind: "person", at: new Date().toISOString() });
  previewDismissed.set(lineageId, made);
}

/** Forgets the preview's changes (a test starts from the sample steps). */
export function resetLocalPreviewStoryChecklists(): void {
  previewChecklistChanges.clear();
  previewDismissed.clear();
}

const HOUR = ONE_HOUR_IN_MILLISECONDS;
const DAY = 24 * HOUR;

/**
 * Fake schedules for the sample Stories, placed relative to the start of today (UTC) so the board and the Schedule page always have something this week:
 * scheduled, overdue (a scheduled time that has passed) and blocked (the newest version could not be published at its time), and several Stories in one week. The sample people are fictional.
 */
function seededScheduleFields(now: Date = new Date()): Record<string, ScheduleFields> {
  const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const at = (days: number, hours: number) => new Date(today + days * DAY + hours * HOUR).toISOString();
  const by = "Preview editor";
  return {
    "preview-item-lineage-review-0": { scheduledPublishAt: at(1, 14), scheduleState: "scheduled", scheduledBy: by, scheduledAt: at(0, 1) },
    "preview-item-lineage-review-1": { scheduledPublishAt: at(2, 18), scheduleState: "scheduled", scheduledBy: by, scheduledAt: at(0, 1) },
    "preview-item-lineage-review-2": { scheduledPublishAt: at(0, -6), scheduleState: "scheduled", scheduledBy: by, scheduledAt: at(-2, 1) },
    "preview-item-lineage-review-3": { scheduledPublishAt: at(3, 13), scheduleState: "blocked", scheduledBy: by, scheduledAt: at(-1, 1) },
  };
}

/** What an editor changed in this session of the preview: a lineage maps to its new schedule, or to null when it was cleared. */
const previewScheduleChanges = new Map<string, ScheduleFields | null>();
/** When each changed lineage was last changed: a schedule change updates the row, so the board's refresh (rows updated since) picks the card up. */
const previewScheduleTouchedAt = new Map<string, string>();

export function localPreviewScheduleFields(lineageId: string): ScheduleFields {
  return (previewScheduleChanges.has(lineageId) ? previewScheduleChanges.get(lineageId) : seededScheduleFields()[lineageId]) ?? {};
}

/** What the backend does for a schedule change, for the preview: refuses a time that has passed, as the backend does, and records the person. */
export function setLocalPreviewSchedule(lineageId: string, scheduledPublishAt: string | null): ScheduleFields {
  if (scheduledPublishAt !== null && Date.parse(scheduledPublishAt) <= Date.now()) throw new Error("That time has passed.");
  const fields: ScheduleFields | null = scheduledPublishAt === null ? null : { scheduledPublishAt, scheduleState: "scheduled", scheduledBy: "Preview editor", scheduledAt: new Date().toISOString() };
  previewScheduleChanges.set(lineageId, fields);
  previewScheduleTouchedAt.set(lineageId, new Date().toISOString());
  return fields ?? {};
}

/**
 * What the preview says when an editor asks for a suggested time. The preview has no history to learn from, so it stands in for a publication that publishes on weekday
 * mornings: 9:00 in the publication's zone on the first weekday after now and after the latest scheduled sample Story plus a day. (The real backend learns the hours
 * and the gap from the publication's own first publications: src/papyrus_content/publication_cadence.py.)
 */
export function localPreviewSuggestedTime(zone: string, ownLineageId: string | undefined, now: Date = new Date()): string {
  const latest = createLocalPreviewContentItemVersions()
    .filter(version => version.lineageId !== ownLineageId && version.scheduledPublishAt && (version.scheduleState === "scheduled" || version.scheduleState === "publishing"))
    .map(version => Date.parse(version.scheduledPublishAt!))
    .reduce((most, at) => Math.max(most, at), 0);
  const after = Math.max(now.getTime(), latest ? latest + DAY : 0);
  for (let offset = 0; offset < 14; offset += 1) {
    const day = wallTimeOf(new Date(now.getTime() + offset * DAY).toISOString(), zone).date;
    const weekday = new Date(`${day}T12:00:00Z`).getUTCDay();
    if (weekday === 0 || weekday === 6) continue;
    const resolved = resolveWallTime(day, "09:00", zone);
    if (resolved.kind === "ok" && Date.parse(resolved.utc) > after) return resolved.utc;
  }
  throw new Error("The preview found no weekday morning in the next two weeks.");
}

export function resetLocalPreviewSchedules(): void {
  previewScheduleChanges.clear();
  previewScheduleTouchedAt.clear();
}

/**
 * Fake first-publication times for the sample published Stories, placed relative to the start of today (UTC) like the schedules: two went out three days ago,
 * so the Schedule page shows what went out beside what is coming.
 */
function seededPublishedAt(now: Date = new Date()): Record<string, string> {
  const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const at = (days: number, hours: number) => new Date(today + days * DAY + hours * HOUR).toISOString();
  return { "preview-item-lineage-published-0": at(-3, 14), "preview-item-lineage-published-1": at(-3, 18) };
}

/** Every sample published Story first published in [from, to), for the Schedule page. */
export function createLocalPreviewPublishedStories(from: string, to: string): PublishedStoryRow[] {
  const publishedAt = seededPublishedAt();
  return createLocalPreviewContentItemVersions()
    .filter(version => version.lineageId && publishedAt[version.lineageId] && publishedAt[version.lineageId] >= from && publishedAt[version.lineageId] < to)
    .map(version => ({ id: version.id, lineageId: version.lineageId!, title: version.headline || version.title || version.slug, section: version.section ?? null, publishedAt: publishedAt[version.lineageId!] }));
}

/** Every sample Story that has a schedule, for the Schedule page: the rows whose scheduled time falls in [from, to) and whose state is one of `states`. */
export function createLocalPreviewScheduledVersions(from: string, to: string, states: readonly string[]): ContentItemVersionRecord[] {
  return createLocalPreviewContentItemVersions().filter(version => {
    const at = version.scheduledPublishAt;
    return Boolean(at) && at! >= from && at! < to && states.includes(version.scheduleState ?? "");
  });
}

/**
 * The sample localizations: the first published Story told in Spanish (published) and Chinese (still a draft, so it has no board stage), the second in Japanese
 * (published). Each is its own lineage in its original's language group, as the localization procedure writes them (src/papyrus_content/localize/record.py); the
 * published one has the `published` stage the board's Published column reads, so the board has a localization to leave out.
 */
const PREVIEW_LOCALIZATIONS: ReadonlyArray<{ original: string; language: string; published: boolean; hoursAgo: number; headline: string }> = [
  { original: "preview-item-lineage-published-0", language: "es-419", published: true, hoursAgo: 2, headline: "Titular en español" },
  { original: "preview-item-lineage-published-0", language: "zh-Hans", published: false, hoursAgo: 1, headline: "中文标题" },
  { original: "preview-item-lineage-published-1", language: "ja", published: true, hoursAgo: 5, headline: "日本語の見出し" },
];

function createLocalPreviewLocalizationVersions(): ContentItemVersionRecord[] {
  return PREVIEW_LOCALIZATIONS.map(plan => {
    const lineageId = `${plan.original}--${plan.language}`;
    const stage = plan.published ? "published" : null;
    return {
      id: `preview-item-version-${plan.original.replace("preview-item-lineage-", "")}--${plan.language}`, lineageId, versionNumber: 1, stage,
      headStageKey: contentItemHeadStageKey({ stage, versionState: "current" }), type: "article", status: plan.published ? "published" : "draft",
      title: plan.headline, headline: plan.headline, slug: lineageId, section: "news", updatedAt: isoTimestampHoursBeforeBase(plan.hoursAgo), versionCreatedBy: "AI",
      versionState: "current", language: plan.language, languageGroupId: plan.original, syncState: "current",
      metadata: { checklist: summarizeStoryChecklist(previewChecklistOf(lineageId), PREVIEW_CHECKLIST_TEMPLATE.filter(entry => entry.required).map(entry => entry.key), PREVIEW_CHECKLIST_TEMPLATE_VERSION) },
    };
  });
}

/** The localizations of one sample Story's language group, as the language-group index returns them (lib/story-localizations.ts). */
export function createLocalPreviewLocalizationRows(languageGroupId: string): ContentItemVersionRecord[] {
  const fixtureStory = localPreviewStoryFixture()?.stories.find(story => story.lineageId === languageGroupId);
  if (fixtureStory) return (fixtureStory.translations ?? []).map(translation => ({
    id: `${translation.lineageId}-v${translation.versionNumber}`, lineageId: translation.lineageId, versionNumber: translation.versionNumber, stage: translation.stage,
    headStageKey: contentItemHeadStageKey({ stage: translation.stage, versionState: "current" }), type: fixtureStory.type, status: translation.status, title: fixtureStory.title,
    headline: fixtureStory.title, slug: translation.lineageId, section: fixtureStory.section, updatedAt: translation.updatedAt, versionCreatedBy: "AI", versionState: "current",
    language: translation.language, languageGroupId, syncState: "current", metadata: {},
  }));
  return createLocalPreviewLocalizationVersions().filter(version => version.languageGroupId === languageGroupId);
}

export function createLocalPreviewContentItemVersions(): ContentItemVersionRecord[] {
  const fixture = localPreviewStoryFixture();
  if (fixture) return fixture.stories.map(story => ({
    id: story.id, lineageId: story.lineageId, versionNumber: Number(/-v(\d+)$/.exec(story.id)?.[1] ?? 1),
    stage: story.stage, headStageKey: contentItemHeadStageKey({ stage: story.stage, versionState: "current" }), type: story.type,
    language: story.language ?? "en", languageGroupId: story.lineageId, status: story.status, title: story.title, headline: story.headline ?? story.title,
    slug: story.slug, section: story.section, updatedAt: story.updatedAt, versionCreatedBy: "AI", starRating: story.starRating ?? null,
    metadata: { checklist: summarizeStoryChecklist(previewChecklistOf(story.lineageId), PREVIEW_CHECKLIST_TEMPLATE.filter(entry => entry.required).map(entry => entry.key), PREVIEW_CHECKLIST_TEMPLATE_VERSION) },
  }));
  return [...createLocalPreviewOriginalVersions(), ...createLocalPreviewLocalizationVersions()];
}

/** Which positions of the sample headlines each stage shows, so a stage keeps its sample Stories when the stages change: review shows the two pairs that were once copywriting and illustration. */
const SEED_HEADLINE_POSITIONS: Readonly<Record<string, readonly number[]>> = { idea: [0], reporting: [1], review: [2, 3], spiked: [5], held: [6], published: [7] };

function createLocalPreviewOriginalVersions(): ContentItemVersionRecord[] {
  const stageKeys = contentItemStageKeys(getContentItemStageDefinitions());
  return stageKeys.flatMap((stageKey, stageIndex) => {
    const tenantHeadlines = headlinesForSelectedTenant();
    const headlines = (SEED_HEADLINE_POSITIONS[stageKey] ?? [stageIndex]).flatMap(position => tenantHeadlines[position % tenantHeadlines.length]);
    return headlines.map((headline, headlineIndex) => {
      const slug = slugFromHeadline(headline);
      return {
        id: `preview-item-version-${stageKey}-${headlineIndex}`,
        lineageId: `preview-item-lineage-${stageKey}-${headlineIndex}`,
        versionNumber: 1,
        stage: stageKey,
        headStageKey: contentItemHeadStageKey({ stage: stageKey, versionState: "current" }),   // each sample story is its own one-row lineage
        type: "article",
        language: "en", languageGroupId: `preview-item-lineage-${stageKey}-${headlineIndex}`,   // an original is its own language group
        status: stageKey === "published" ? "published" : "draft",
        title: headline,
        headline,
        slug,
        section: headlineIndex === 0 ? "news" : "features",
        updatedAt: isoTimestampHoursBeforeBase(stageIndex * 3 + headlineIndex),
        versionCreatedBy: stageKey === "idea" && headlineIndex === 0 ? "AI" : "Preview editor",
        starRating: PREVIEW_STORY_STARS[`${stageKey}-${headlineIndex}`] ?? null,
        ...localPreviewScheduleFields(`preview-item-lineage-${stageKey}-${headlineIndex}`),
        ...(previewScheduleTouchedAt.has(`preview-item-lineage-${stageKey}-${headlineIndex}`) ? { updatedAt: previewScheduleTouchedAt.get(`preview-item-lineage-${stageKey}-${headlineIndex}`) } : {}),
        metadata: { checklist: summarizeStoryChecklist(previewChecklistOf(`preview-item-lineage-${stageKey}-${headlineIndex}`), PREVIEW_CHECKLIST_TEMPLATE.filter(entry => entry.required).map(entry => entry.key), PREVIEW_CHECKLIST_TEMPLATE_VERSION) },
      };
    });
  });
}

/** Sample References that were accepted without an editor, for the "Accepted automatically" list: written as the router writes them. */
const PREVIEW_AUTO_ACCEPTED: ReadonlyArray<{ title: string; host: string; hoursAgo: number; actor: "auto:cyclotron" | "auto:rule" | "editor"; confidence?: number; monitor?: string }> = [
  { title: "Harbor commission publishes its dredging schedule for the winter", host: "harbor-commission.example.test", hoursAgo: 3, actor: "auto:cyclotron", confidence: 0.97 },
  { title: "Daily ferry timetable, revised", host: "ferries.example.test", hoursAgo: 9, actor: "auto:rule", monitor: "ferry-notices" },
  { title: "What the school board's redistricting maps leave out", host: "ledger.example.test", hoursAgo: 14, actor: "auto:cyclotron", confidence: 0.93 },
  { title: "Zoning reversal: the three documents behind the vote", host: "city-records.example.test", hoursAgo: 20, actor: "editor" },
  { title: "Lighthouse keepers' logbooks, digitised", host: "archive.example.test", hoursAgo: 31, actor: "auto:cyclotron", confidence: 0.91 },
  { title: "Council meeting agenda, week 44", host: "council.example.test", hoursAgo: 40, actor: "auto:rule", monitor: "council-agendas" },
  { title: "A bakery that outlasted four recessions", host: "market-gazette.example.test", hoursAgo: 55, actor: "auto:cyclotron", confidence: 0.9 },
];

/**
 * What the preview holds of each sample Reference (`Reference.captureState`, the rule in lib/reference-capture.ts): some captured, some cut off,
 * some only an address, one still being captured, so the Captured filter and the home page's capture list have something to show.
 */
const PREVIEW_AUTO_CAPTURE_STATES: readonly string[] = ["none", "thin", "full", "none", "running", "full", "thin"];
const PREVIEW_CAPTURE_STATES: readonly string[] = ["none", "none", "full", "none", "none"];

function previewAutoAcceptedReason(plan: (typeof PREVIEW_AUTO_ACCEPTED)[number]): string {
  if (plan.actor === "auto:rule") {
    return `Accepted automatically by the ${plan.monitor} monitor's rule (every collected item): it delivers only items that match the rule, so there is no relevance prediction and the match is the acceptance. An editor can still Reject it.`;
  }
  return `Accepted automatically by the Cyclotron: it was ${((plan.confidence ?? 0) * 100).toFixed(1)}% sure this is relevant, at or above the 90.0% learned from 42 editor votes (estimated accept rate 97.6%, 95% lower bound 91.0%, target 90%), and nobody voted within 2.0 days, the 90% quantile of how long editors take. An editor can still Reject it.`;
}

export function createLocalPreviewReferences(): ReferenceRecord[] {
  const curationStatuses = ["pending", "accepted", "accepted", "rejected", "pending"];
  const autoAccepted: ReferenceRecord[] = PREVIEW_AUTO_ACCEPTED.map((plan, index) => {
    const at = isoTimestampHoursBeforeBase(plan.hoursAgo);
    const editor = plan.actor === "editor";
    return {
      id: `preview-auto-reference-${index}`,
      lineageId: `preview-auto-reference-lineage-${index}`,
      versionNumber: 1,
      versionState: "current",
      corpusId: "preview-corpus",
      externalItemId: `preview-auto-source-${index}`,
      title: plan.title,
      sourceUri: `https://${plan.host}/story-${index + 1}`,
      curationStatus: "accepted",
      curationStatusKey: "preview-corpus#accepted",
      curationStatusUpdatedAt: at,
      curationStatusUpdatedBy: editor ? "preview-editor" : plan.actor,
      curationStatusReason: editor ? "Primary source for the zoning story." : previewAutoAcceptedReason(plan),
      curationActorKind: editor ? "human" : plan.actor === "auto:rule" ? "rule" : "cyclotron",
      importedAt: isoTimestampHoursBeforeBase(plan.hoursAgo + 50),
      captureState: PREVIEW_AUTO_CAPTURE_STATES[index] ?? "full",
      updatedAt: at,
      // One rated, one rated low, the rest unrated: the preview shows filled and empty stars (the shape is the difference).
      ...(index === 0 ? { starRating: 5, starRatedAt: at, starRatedBy: "preview-editor" } : index === 1 ? { starRating: 2, starRatedAt: at, starRatedBy: "preview-editor" } : {}),
    };
  });
  const sampled = curationStatuses.map((curationStatus, index): ReferenceRecord => ({
    id: `preview-reference-${index}`,
    lineageId: `preview-reference-lineage-${index}`,
    versionNumber: 1,
    versionState: "current",
    corpusId: "preview-corpus",
    externalItemId: `preview-source-${index}`,
    title: `Source document ${index + 1}: municipal filing excerpt`,
    curationStatus,
    curationStatusKey: curationStatus,
    curationStatusReason: curationStatus === "rejected" ? "Duplicate of an earlier filing." : null,
    importedAt: isoTimestampHoursBeforeBase(index * 5),
    captureState: PREVIEW_CAPTURE_STATES[index] ?? "none",
    updatedAt: isoTimestampHoursBeforeBase(index * 5),
    ...(index === 1 ? { starRating: 4, starRatedAt: isoTimestampHoursBeforeBase(5), starRatedBy: "preview-editor" } : {}),
  }));
  return [...sampled, ...autoAccepted];
}

export function createLocalPreviewAssignments(): AssignmentRecord[] {
  const contentItemVersions = createLocalPreviewContentItemVersions();
  const assignmentTypeKeys = ["research", "reporting", "copywriting"];
  const statuses = ["queued", "claimed", "completed"];
  const assignmentsOnContentItems = contentItemVersions.slice(0, 9).map((version, index) => ({
    id: `preview-assignment-${index}`,
    assignmentTypeKey: assignmentTypeKeys[index % assignmentTypeKeys.length],
    queueKey: assignmentTypeKeys[index % assignmentTypeKeys.length],
    queueStatusKey: `${assignmentTypeKeys[index % assignmentTypeKeys.length]}#${statuses[index % statuses.length]}`,
    status: statuses[index % statuses.length],
    priority: 2,
    title: `${assignmentTypeKeys[index % assignmentTypeKeys.length]} for: ${version.headline}`,
    itemLineageId: version.lineageId,
    createdAt: isoTimestampHoursBeforeBase(index * 2),
    updatedAt: isoTimestampHoursBeforeBase(index * 2),
  }));
  const assignmentsWithoutContentItem = ["Pitch: community radio partnership", "Backfill the archive index"].map((title, index) => ({
    id: `preview-assignment-standalone-${index}`,
    assignmentTypeKey: "research",
    queueKey: "research",
    queueStatusKey: "research#queued",
    status: "queued",
    priority: 2,
    title,
    createdAt: isoTimestampHoursBeforeBase(index),
    updatedAt: isoTimestampHoursBeforeBase(index),
  }));
  return [...assignmentsOnContentItems, ...assignmentsWithoutContentItem];
}

export function createLocalPreviewRealPublishedVersions(): ContentItemVersionRecord[] {
  return [];
}

export function createLocalPreviewEditableArticle(id: string): EditableArticle | null {
  const version = createLocalPreviewContentItemVersions().find(candidate => candidate.id === id);
  if (!version) return null;
  const headline = version.headline || version.title || version.slug;
  const fixture = localPreviewStoryFixture();
  const written = fixture?.articles.find(article => article.id === id);
  const dek = fixture?.stories.find(story => story.id === id)?.dek;
  return {
    id: version.id,
    lineageId: version.lineageId,
    type: version.type,
    section: version.section ?? null,
    slug: version.slug,
    frontMatterYaml: written?.frontMatter ?? (fixture
      ? `title: ${JSON.stringify(headline)}\nsection: ${version.section ?? ""}${dek ? `\ndek: ${JSON.stringify(dek)}` : ""}`
      : `title: ${headline}\nsection: ${version.section ?? ""}`),
    bodyMarkus: written?.bodyMarkus ?? `# ${headline}\n\nThe local preview shows this story's record. Its full body text is loaded from the live backend.`,
    contentHash: null,
    status: version.status === "published" ? "published" : "draft",
    versionNumber: version.versionNumber,
    aliases: [],
    everPublished: version.status === "published",
    starRating: version.starRating ?? null,
    starSuggestion: version.starRating ? null : PREVIEW_STORY_SUGGESTIONS[version.lineageId] ?? null,
    newsroomPath: storyNewsroomPath(version),
  };
}

export function recordLocalPreviewDesk(articleId: string, deskId: string | null): void {
  const version = createLocalPreviewContentItemVersions().find(candidate => candidate.id === articleId);
  if (version) version.section = deskId;
}

const previewSavedVersions = new Map<string, TrailVersion[]>();
const previewLineageByVersionId = new Map<string, string>();

export function recordLocalPreviewVersion(lineageId: string, version: TrailVersion): void {
  previewSavedVersions.set(lineageId, [version, ...(previewSavedVersions.get(lineageId) ?? [])]);
  previewLineageByVersionId.set(version.id, lineageId);
}

const previewCreatedStories = new Set<string>();

/** A Story the local preview made this session (its first version's id is its lineage), so its newsroom address opens it. */
export function recordLocalPreviewStory(lineageId: string): void {
  previewCreatedStories.add(lineageId);
}

/** The lineages the local preview made this session. */
export function localPreviewCreatedStories(): string[] {
  return [...previewCreatedStories];
}

export function lineageForPreviewVersion(versionId: string): string | null {
  return previewLineageByVersionId.get(versionId) ?? null;
}

/** The demo story that is based on a demo Reference, so the story view and the Reference view can show the link without a backend. */
const PREVIEW_BASED_ON = {
  storyLineageId: "demo-article-published",
  storyTitle: "Harbor Cranes Return",
  referenceLineageId: "reference-knowledge-corpus-demo-source-history-002",
};
const PREVIEW_IMAGE = "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="96" height="72"><rect width="96" height="72" fill="#cbd5c0"/></svg>');

function previewBasedOnReference(): TrailReference {
  return {
    relationId: "preview-story-reference-relation", predicate: "uses_evidence", referenceId: "reference-knowledge-corpus-demo-source-history-002", referenceLineageId: PREVIEW_BASED_ON.referenceLineageId,
    title: "Foundation Model Scaling Retrospective", sourceUri: "https://history.example.org/scaling-retrospective", siteName: "history.example.org", previewImageUrl: PREVIEW_IMAGE,
    role: "based_on", note: null, citationKey: null, addedBy: "papyrus-cli", addedAt: isoTimestampHoursBeforeBase(30),
  };
}

const previewAssignments = new Map<string, TrailAssignment[]>();

/** A research assignment made in the local preview: it stays `open`, because no worker runs there. */
export function recordLocalPreviewAssignment(lineageId: string, plan: ResearchAssignmentPlan): void {
  const created = String(plan.assignment.createdAt);
  const assignment: TrailAssignment = {
    id: plan.assignment.id, title: String(plan.assignment.title), assignmentTypeKey: String(plan.assignment.assignmentTypeKey), status: "open", assigneeKey: null, summary: null,
    createdAt: created, direction: String(plan.metadata.direction),
    events: [{ id: plan.event.id, eventType: "created", fromStatus: null, toStatus: "open", actorLabel: "You", note: String(plan.event.note), createdAt: created }],
  };
  previewAssignments.set(lineageId, [assignment, ...(previewAssignments.get(lineageId) ?? [])]);
}

const PREVIEW_PACKET: ResearchPacketView = {
  summary: "The harbor authority approved the crane contract in March, and two independent filings agree on the cost. Delivery dates differ between the authority and the contractor.",
  recommendedAngle: "Lead with the cost both filings agree on, then the dispute over delivery dates.",
  claims: [
    { claim: "The authority approved a contract for four cranes in March.", sources: [
      { rank: 1, url: "https://authority.example.org/minutes/march", title: "March board minutes", domain: "authority.example.org" },
      { rank: 2, url: "https://news.example.net/cranes-approved", title: "Cranes approved for the harbor", domain: "news.example.net" }] },
    { claim: "Delivery is scheduled to start in September.", snippetOnly: true, sources: [{ rank: 3, url: "https://contractor.example.com/schedule", title: "Delivery schedule", domain: "contractor.example.com" }] },
    { claim: "The contract is worth 41 million dollars.", sources: [{ rank: 2, url: "https://news.example.net/cranes-approved", title: "Cranes approved for the harbor", domain: "news.example.net" }] },
  ],
  disagreements: [{ topic: "Delivery date", positions: [
    { position: "The authority says the first crane arrives in June.", sources: [{ rank: 1, url: "https://authority.example.org/minutes/march", title: "March board minutes", domain: "authority.example.org" }] },
    { position: "The contractor says September.", sources: [{ rank: 3, url: "https://contractor.example.com/schedule", title: "Delivery schedule", domain: "contractor.example.com" }] }] }],
  openQuestions: ["Who pays for the rail spur the cranes need?", "Was the second bidder disqualified?"],
  unverifiedClaims: [
    { claim: "The contractor has delivered late on two earlier harbor projects.", verdict: "needs_check", sources: [{ rank: 3, url: "https://contractor.example.com/schedule", title: "Delivery schedule", domain: "contractor.example.com" }], reasons: ["The source only partly supports this"] },
    { claim: "Delivery will start in July.", verdict: "contradicted", sources: [{ rank: 3, url: "https://contractor.example.com/schedule", title: "Delivery schedule", domain: "contractor.example.com" }], reasons: ["A source says otherwise"] },
    { claim: "Mayor Rodney Hale signed the contract in March.", verdict: "not_shown", sources: [{ rank: 1, url: "https://authority.example.org/minutes/march", title: "March board minutes", domain: "authority.example.org" }], reasons: ["Not in the cited source: Rodney"] },
    { claim: "The second bidder withdrew.", verdict: "unchecked", sources: [{ rank: 2, url: "https://news.example.net/cranes-approved", title: "Cranes approved for the harbor", domain: "news.example.net" }], reasons: ["The run ran short of time before this claim was checked"] },
  ],
  factCheckSummary: "12 verified, 8 need a check, 2 contradicted, 6 not shown by the sources; 23 rest on one site",
  readingSummary: "Read 2 of 3 sources, 1 of them in part. 1 could not be opened, so claims from them rest on search snippets.",
  notOpened: ["https://contractor.example.com/schedule"],
  directionGaps: [],
  sourceCount: 3,
};

function previewResearchAssignments(): TrailAssignment[] {
  const at = (hours: number) => isoTimestampHoursBeforeBase(hours);
  const research = (id: string, status: string, hours: number, direction: string, events: TrailAssignment["events"], packet: ResearchPacketView | null = null): TrailAssignment => ({
    id, title: "Harbor Cranes Return", assignmentTypeKey: "research.multi", status, assigneeKey: status === "open" ? null : "papyrus-research-worker", summary: null, createdAt: at(hours), direction, packet, events,
  });
  const event = (id: string, eventType: string, toStatus: string, hours: number, note: string, fromStatus: string | null = null) => ({ id, eventType, fromStatus, toStatus, actorLabel: eventType === "created" ? "An Editor" : "papyrus-research-worker", note, createdAt: at(hours) });
  return [
    research("preview-research-waiting", "open", 1, "Find out whether the contractor has missed deadlines on other harbor work.", [event("w1", "created", "open", 1, "Created research assignment: Harbor Cranes Return")]),
    research("preview-research-running", "claimed", 3, "Check the cost figure against the authority's budget filings.", [event("r1", "created", "open", 3, "Created research assignment: Harbor Cranes Return"), event("r2", "claim", "claimed", 2.5, "The research worker started this assignment.", "open")]),
    research("preview-research-failed", "failed", 8, "List the other ports that bought cranes from the same maker.", [event("f1", "created", "open", 8, "Created research assignment: Harbor Cranes Return"), event("f2", "claim", "claimed", 7.5, "The research worker started this assignment.", "open"), event("f3", "research.failed", "failed", 7, "multi-search found no sources: no search provider answered", "claimed")]),
    research("preview-research-finished", "completed", 20, "Confirm the contract date and amount, and find where the sources disagree.", [event("d1", "created", "open", 20, "Created research assignment: Harbor Cranes Return"), event("d2", "claim", "claimed", 19.5, "The research worker started this assignment.", "open"), event("d3", "research.completed", "completed", 19, "Research finished; the packet is on the assignment.", "claimed")], PREVIEW_PACKET),
  ];
}

export function createLocalPreviewReportingTrail(lineageId: string): StoryReportingTrail {
  const saved = previewSavedVersions.get(lineageId) ?? [];
  const fixtureReferences = localPreviewStoryFixture()?.articles.find(article => article.lineageId === lineageId)?.links?.references ?? [];
  const references = lineageId === PREVIEW_BASED_ON.storyLineageId ? [previewBasedOnReference()] : fixtureReferences.flatMap((reference): TrailReference[] =>
    reference.role === "based_on" || reference.role === "consulted" || reference.role === "cited" ? [{
      relationId: `preview-${reference.referenceLineageId}`, predicate: "uses_evidence", referenceId: reference.referenceLineageId, referenceLineageId: reference.referenceLineageId,
      title: reference.title, sourceUri: null, siteName: null, previewImageUrl: null, role: reference.role, note: null, citationKey: reference.citationKey, addedBy: null, addedAt: null,
    }] : []);
  const assignments = [...(previewAssignments.get(lineageId) ?? []), ...(lineageId === PREVIEW_BASED_ON.storyLineageId ? previewResearchAssignments() : [])];
  const basedOn = lineageId === PREVIEW_BASED_ON.storyLineageId;
  return { ...EMPTY_STORY_REPORTING_TRAIL, versions: saved, references, assignments, threads: basedOn ? [previewStoryThread()] : [], agentNotes: basedOn ? previewAgentNotes() : [] };
}

function previewStoryThread(): TrailThread {
  return { id: "preview-story-thread", title: PREVIEW_BASED_ON.storyTitle, threadKind: "story_reporting", summary: null, messages: [
    { id: "preview-story-message-1", sequenceNumber: 1, messageKind: "note", authorLabel: "ryan", summary: "Check the second source before we lean on it", content: "The vendor post is the only source for the benchmark number. Ask for the paper.", createdAt: "2026-11-03T14:05:00Z" },
  ] };
}

/** Two synthetic AI agent notes, one tied to a draft version, for reviewing how the trail labels them. */
function previewAgentNotes(): TrailAgentNote[] {
  return [
    { id: "preview-agent-note-1", agent: "ChatGPT", summary: "The vendor's benchmark matches the paper's table 3", body: "Compared the vendor post with the paper. The headline figure matches table 3; the post leaves out the two failed runs reported in the appendix.\n\nOpen question: which hardware the vendor used.", referenceLineageId: null, versionNumber: 2, createdAt: "2026-11-03T14:20:00Z" },
    { id: "preview-agent-note-2", agent: "Claude", summary: "No second independent replication found", body: "Searched the usual venues and two preprint servers. Nobody has replicated the result yet.", referenceLineageId: null, versionNumber: null, createdAt: "2026-11-03T13:10:00Z" },
  ];
}

export function createLocalPreviewStoriesForReference(referenceLineageId: string): ReferenceStory[] {
  if (referenceLineageId !== PREVIEW_BASED_ON.referenceLineageId) return [];
  return [{ relationId: "preview-story-reference-relation", itemId: PREVIEW_BASED_ON.storyLineageId, lineageId: PREVIEW_BASED_ON.storyLineageId, title: PREVIEW_BASED_ON.storyTitle, stage: "reporting", role: "based_on" }];
}

export function createLocalPreviewMediaAssets(_itemId: string): MediaAssetRecord[] {
  return [];
}

type PreviewSuggestionPlan = {
  label: "include" | "exclude";
  confidence: number;
  curation: "none" | "human" | "service" | "delegated";
  provenance: boolean;
};

const PREVIEW_SUGGESTION_PLANS: readonly PreviewSuggestionPlan[] = [
  { label: "include", confidence: 0.91, curation: "none", provenance: true },
  { label: "include", confidence: 0.86, curation: "human", provenance: true },
  { label: "exclude", confidence: 0.72, curation: "service", provenance: true },
  { label: "exclude", confidence: 0.88, curation: "delegated", provenance: true },
  { label: "exclude", confidence: 0.64, curation: "none", provenance: false },
];

const PREVIEW_CYCLOTRON_ID = "papyrus-relevance";

/**
 * Fixture data for reviewing the cyclotron suggestion UI without a backend:
 * suggestions with provenance on the first references, a mix of human and
 * non-human votes recorded on the References, and a live-agreement payload.
 */
export function createLocalPreviewCyclotronFixtures(references: ReferenceRecord[]): {
  relations: SemanticRelationRecord[];
  /** The first few References with a latest vote recorded on them, by Reference id. */
  votedReferences: Map<string, ReferenceRecord>;
  shadowAgreement: ShadowAgreement;
} {
  const relations: SemanticRelationRecord[] = [];
  const votedReferences = new Map<string, ReferenceRecord>();
  references.slice(0, PREVIEW_SUGGESTION_PLANS.length).forEach((reference, index) => {
    const plan = PREVIEW_SUGGESTION_PLANS[index];
    const lineageId = reference.lineageId ?? reference.id;
    const decidedAt = isoTimestampHoursBeforeBase(40 - index);
    relations.push({
      id: `preview-relevance-relation-${index}`,
      relationState: "current",
      predicate: "relevance_decision_is",
      subjectKind: "reference",
      subjectId: reference.id,
      subjectLineageId: lineageId,
      objectKind: "semanticNode",
      objectId: `semantic-node-relevance-${plan.label}-v1`,
      objectLineageId: `semantic-node-relevance-${plan.label}`,
      subjectStateKey: `reference#${lineageId}#current`,
      objectStateKey: `semanticNode#semantic-node-relevance-${plan.label}#current`,
      objectSubjectStateKey: `semanticNode#semantic-node-relevance-${plan.label}#current#reference`,
      predicateObjectStateKey: `relevance_decision_is#semanticNode#semantic-node-relevance-${plan.label}#current`,
      subjectVersionKey: `reference#${reference.id}`,
      objectVersionKey: `semanticNode#semantic-node-relevance-${plan.label}-v1`,
      confidence: plan.confidence,
      modelVersion: "4",
      reviewRecommended: false,
      metadata: JSON.stringify({
        decisionId: `preview-decision-${index}`,
        label: plan.label,
        probabilities: { include: plan.label === "include" ? plan.confidence : 1 - plan.confidence, exclude: plan.label === "exclude" ? plan.confidence : 1 - plan.confidence },
        version: 4,
        decidedAt,
        labels: ["include", "exclude"],
        positiveLabel: "include",
        question: "Should this source be used as evidence for the publication?",
        cyclotronId: PREVIEW_CYCLOTRON_ID,
        ...(plan.provenance ? {
          provenance: {
            labelSet: ["include", "exclude"],
            doctrineFingerprint: "3f9c2a71d80b46e5",
            teachingFingerprint: "b71e04c9aa5d2f13",
            teachingLabels: 37,
            primingExamples: 6,
          },
        } : {}),
      }),
    } as SemanticRelationRecord);
    if (plan.curation !== "none") {
      // A Reference keeps its latest vote on itself (no Message): the details sit in its curation* fields.
      votedReferences.set(reference.id, {
        ...reference,
        curationStatusUpdatedAt: isoTimestampHoursBeforeBase(30 - index),
        curationStatusUpdatedBy: plan.curation === "delegated" ? "Maya Okafor" : reference.curationStatusUpdatedBy,
        curationActorKind: plan.curation === "service" ? "agent" : "human",
        curationDelegation: plan.curation === "delegated" ? {
          delegationId: "curation-delegation-9b1f6c24",
          relayedBy: "newsroom-reporter",
          instruction: "Reject that one, it duplicates the filing from Tuesday.",
        } : null,
      });
    }
  });
  return {
    relations,
    votedReferences,
    shadowAgreement: {
      schema: SHADOW_AGREEMENT_SCHEMA,
      comparisons: 23,
      agreement: 0.87,
      precision: 0.9,
      recall: 0.82,
      confusion: { truePositive: 9, falsePositive: 1, falseNegative: 2, trueNegative: 11 },
      computedAt: isoTimestampHoursBeforeBase(3),
      positiveLabel: "include",
      loop: { enabled: true, stoppedBecause: "daily decision cap", lastSweepAt: isoTimestampHoursBeforeBase(3), maxDecisionsPerDay: 50 },
    },
  };
}
