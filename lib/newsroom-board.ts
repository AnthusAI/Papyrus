import type { KanbanConfig, KanbanIssue, KanbanSortFieldRule } from "@kanbus/ui";
import type { AssignmentRecord } from "./category-repository";
import {
  ASSIGNMENT_PHASE_STAGE_KEYS,
  PUBLISHED_STAGE_KEY,
  canonicalContentItemStage,
  contentItemStageKeys,
  contentItemStageLabel,
  isStoryItemType,
  latestVersionPerContentItem,
  type ContentItemVersionRecord,
} from "./content-item-lifecycle";
import { contentItemExcerpt } from "./front-matter-fields";
import { assignmentStatusLabel } from "./newsroom-assignments";
import { scheduleFromFields, type StorySchedule } from "./story-schedule";
import { storyChecklistSummary, storyClaims, type StoryChecklistSummary, type StoryClaim } from "./story-checklist";
import { getContentItemName, getContentItemStageDefinitions } from "./site-brand";
import { storyNewsroomPath } from "./story-newsroom-address";
import { isTranslationRow, languageGroupKey } from "./story-localizations";

export type NativeBoardKind = "contentItem" | "assignment";
export interface NativeBoardIssue extends KanbanIssue {
  kind: NativeBoardKind;
  nativeId: string;
  nativeStatus: string;
  href: string;
  /** A Story card's version record id: the version its drawer opens (the card's href is the Story's newsroom address, which names no version). */
  versionId?: string;
  /** A few lines to show under the headline: the blurb, else the subtitle. */
  excerpt?: string;
  /** The quiet path shown where a board would print the ID, e.g. `articles/my-slug` or `assignments/write-it`. */
  displayId: string;
  /** A Story's private 1-5 rating (null unrated); undefined when the card was not read from an Item row, so it cannot be rated here. */
  starRating?: number | null;
  /** The Story's checklist counts, read from its version's metadata; undefined for a Story with no checklist yet. */
  checklist?: StoryChecklistSummary;
  /** The status of each cited sentence of the draft (the Fact-check step's claim list), read from its version's metadata; undefined when there are none. */
  claims?: StoryClaim[];
  /** When the Story's version goes live, if it is scheduled (lib/story-schedule.ts). */
  schedule?: StorySchedule;
  /** The language this card's Story is written in (the original's), and the key its localizations are read by (lib/story-localizations.ts). */
  language?: string;
  languageGroupKey?: string;
}

function slugify(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}

/** Section and slug for a content item, falling back to the publication's board path segment. */
export function contentItemDisplayId(version: { section?: string | null; slug?: string | null; lineageId: string }): string {
  const section = slugify(version.section ?? "") || contentItemBoardPathSegment();
  return `${section}/${slugify(version.slug ?? "") || version.lineageId.slice(0, 8)}`;
}

/** Assignments have no slug: use the title as one, else a short id. */
export function assignmentDisplayId(assignment: { id: string; title?: string | null }): string {
  const titleSlug = slugify(assignment.title ?? "").slice(0, 48).replace(/-+$/g, "");
  return `assignments/${titleSlug || assignment.id.slice(0, 8)}`;
}

/** `formatIssueId` for the Kanbus UI: the host-provided path, never the raw `kind:id` prefix. */
export function formatNativeIssueId(issue: KanbanIssue): string {
  const displayId = (issue as Partial<NativeBoardIssue>).displayId;
  if (displayId) return displayId;
  return issue.id.replace(/^[A-Za-z]+:/, "").slice(0, 12);
}

export function contentItemBoardPathSegment(): string {
  return getContentItemName().plural.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "articles";
}

export function contentItemBoardType(): string {
  return getContentItemName().singular.toLowerCase();
}

export const ASSIGNMENT_BOARD_TYPE = "assignment";

/** Where an Idea came from, shown as a labelled marker on its card (priority slot: the card prints the name and CSS adds the icon). */
export const IDEA_ORIGIN_PRIORITIES = { generated: 3, person: 4 } as const;
export const IDEA_ORIGIN_LABELS = { generated: "Generated", person: "Started by a person" } as const;
const GENERATED_METADATA_ORIGINS = ["monitor", "idea_pipeline", "generated"];

/** A story is generated when it was recorded by "AI" (the attribution label) or its metadata names a machine origin; otherwise a person started it. */
export function ideaOrigin(version: Pick<ContentItemVersionRecord, "versionCreatedBy" | "metadata">): "generated" | "person" {
  const metadata = typeof version.metadata === "string" ? safeJson(version.metadata) : version.metadata;
  const origin = (metadata as { origin?: unknown } | null | undefined)?.origin;
  if (typeof origin === "string" && GENERATED_METADATA_ORIGINS.includes(origin)) return "generated";
  return (version.versionCreatedBy ?? "").trim().toLowerCase() === "ai" ? "generated" : "person";
}

function safeJson(text: string): unknown {
  try { return JSON.parse(text); } catch { return null; }
}

const ASSIGNMENT_STATUSES_BEFORE_OTHERS = ["open", "claimed"];
const ASSIGNMENT_STATUSES_AFTER_OTHERS = ["completed", "canceled"];

function scheduleOf(version: ContentItemVersionRecord): { schedule?: StorySchedule } {
  const schedule = scheduleFromFields(version);
  return schedule ? { schedule } : {};
}

function checklistOf(version: ContentItemVersionRecord): { checklist?: StoryChecklistSummary; claims?: StoryClaim[] } {
  const checklist = storyChecklistSummary(version.metadata);
  const claims = storyClaims(version.metadata);
  return { ...(checklist ? { checklist } : {}), ...(claims.length ? { claims } : {}) };
}

/** One card per content item, in the column for its lifecycle stage; its assignments are counted on the card. */
export function projectContentItemBoard(records: {
  contentItemVersions: readonly ContentItemVersionRecord[];
  assignments?: readonly AssignmentRecord[];
}): NativeBoardIssue[] {
  const assignmentCountByContentItem = new Map<string, number>();
  for (const assignment of records.assignments ?? []) {
    if (assignment.itemLineageId) {
      assignmentCountByContentItem.set(assignment.itemLineageId, (assignmentCountByContentItem.get(assignment.itemLineageId) ?? 0) + 1);
    }
  }
  const contentItemType = contentItemBoardType();
  const stageDefinitions = getContentItemStageDefinitions();
  const stageKeys = contentItemStageKeys(stageDefinitions);
  // The loaders already ask for story types only; this keeps a non-story Item out of the cards and the counts whatever fed it in.
  // A Story is one card: a localization (a row whose language group is another lineage) is never a card of its own; the original is.
  const contentItemVersionsOnBoard = latestVersionPerContentItem(records.contentItemVersions.filter(version => isStoryItemType(version.type) && !isTranslationRow(version)))
    .map(version => ({ version, stage: canonicalContentItemStage(version.stage ?? "idea", stageDefinitions) }))
    .filter(({ stage }) => stageKeys.includes(stage) || !ASSIGNMENT_PHASE_STAGE_KEYS.includes(stage));
  return contentItemVersionsOnBoard.map(({ version, stage }) => {
    const workCount = assignmentCountByContentItem.get(version.lineageId) ?? 0;
    return {
      id: `contentItem:${version.lineageId}`, nativeId: version.lineageId, kind: "contentItem" as const, type: contentItemType,
      title: version.headline || version.title || version.slug, nativeStatus: stage, status: `${contentItemType}/${stage}`,
      priority: stage === "idea" ? IDEA_ORIGIN_PRIORITIES[ideaOrigin(version)] : 2, description: workCount ? `${workCount} assignment${workCount === 1 ? "" : "s"} on this ${contentItemType}.` : undefined,
      updated_at: version.updatedAt ?? undefined, href: storyNewsroomPath(version), versionId: version.id,
      excerpt: contentItemExcerpt(version), displayId: contentItemDisplayId(version), starRating: version.starRating,
      ...checklistOf(version), ...scheduleOf(version),
      ...(version.language ? { language: version.language } : {}), ...(languageGroupKey(version) ? { languageGroupKey: languageGroupKey(version)! } : {}),
    };
  });
}

/** One card per assignment, in the column for its status. */
export function projectAssignmentBoard(assignments: readonly AssignmentRecord[]): NativeBoardIssue[] {
  return assignments.map(row => ({
    id: `assignment:${row.id}`, nativeId: row.id, kind: "assignment" as const, type: ASSIGNMENT_BOARD_TYPE,
    title: row.title, nativeStatus: row.status, status: `${ASSIGNMENT_BOARD_TYPE}/${row.status}`,
    priority: row.priority ?? 2, assignee: row.assigneeId || undefined,
    description: row.summary || row.brief || undefined,
    created_at: row.createdAt, updated_at: row.updatedAt,
    href: `/newsroom/assignments/${encodeURIComponent(row.id)}`, displayId: assignmentDisplayId(row),
  }));
}

export function contentItemColumnOrder(
  stagesPresentOnBoard: readonly string[],
  stageKeys: readonly string[] = contentItemStageKeys(getContentItemStageDefinitions()),
): string[] {
  const unrecognizedStages = [...new Set(stagesPresentOnBoard)].filter(stage => !stageKeys.includes(stage));
  const stageBeforeWhichUnrecognizedStagesSit = stageKeys.includes(PUBLISHED_STAGE_KEY) ? PUBLISHED_STAGE_KEY : stageKeys[stageKeys.length - 1];
  const insertionIndex = stageKeys.indexOf(stageBeforeWhichUnrecognizedStagesSit);
  return [...stageKeys.slice(0, insertionIndex), ...unrecognizedStages, ...stageKeys.slice(insertionIndex)];
}

export function assignmentColumnOrder(statusesPresentOnBoard: readonly string[]): string[] {
  const knownStatuses = [...ASSIGNMENT_STATUSES_BEFORE_OTHERS, ...ASSIGNMENT_STATUSES_AFTER_OTHERS];
  const otherStatuses = [...new Set(statusesPresentOnBoard)].filter(status => !knownStatuses.includes(status));
  return [...ASSIGNMENT_STATUSES_BEFORE_OTHERS, ...otherStatuses, ...ASSIGNMENT_STATUSES_AFTER_OTHERS];
}

/**
 * Kanbus's default column order is oldest-created first, and our content items carry no `created_at`, so without this every
 * column listed its cards by id. Newest first by `updated_at`: it is the order the stage pages load in, and the only time a
 * paged content item has (each save is a new version, so `createdAt` is the last edit, not the story's start).
 */
export const NEWEST_FIRST: KanbanSortFieldRule[] = [{ field: "updated_at", direction: "desc" }];

function boardConfigForType(type: string, columns: readonly { key: string; name: string; collapsed?: boolean }[]): KanbanConfig {
  const statuses = columns.map(column => ({ ...column, category: "native" }));
  return {
    hierarchy: [], types: [type], statuses,
    categories: [{ name: "native" }],
    priorities: { [IDEA_ORIGIN_PRIORITIES.generated]: { name: IDEA_ORIGIN_LABELS.generated }, [IDEA_ORIGIN_PRIORITIES.person]: { name: IDEA_ORIGIN_LABELS.person } }, type_colors: {},
    sort_order: Object.fromEntries(statuses.map(status => [status.key, [...NEWEST_FIRST]])),
    workflows: { [type]: Object.fromEntries(statuses.map(status => [status.key, []])) },
  };
}

/** Content items read left to right through the lifecycle; stages marked collapsed-until-opened start collapsed. */
export function contentItemBoardConfig(issues: readonly NativeBoardIssue[]): KanbanConfig {
  const contentItemType = contentItemBoardType();
  return boardConfigForType(contentItemType, contentItemColumnOrder(issues.map(issue => issue.nativeStatus))
    .map(stage => ({
      key: `${contentItemType}/${stage}`,
      name: contentItemStageLabel(stage, getContentItemStageDefinitions()),
      collapsed: getContentItemStageDefinitions().some(definition => definition.key === stage && definition.collapsedUntilOpened),
    })));
}

export function assignmentBoardConfig(issues: readonly NativeBoardIssue[]): KanbanConfig {
  return boardConfigForType(ASSIGNMENT_BOARD_TYPE, assignmentColumnOrder(issues.map(issue => issue.nativeStatus))
    .map(status => ({ key: `${ASSIGNMENT_BOARD_TYPE}/${status}`, name: assignmentStatusLabel(status) })));
}

function matchesDesk(candidate: string | null | undefined, deskId: string): boolean {
  return Boolean(candidate) && candidate!.trim().toLowerCase() === deskId.trim().toLowerCase();
}

export function deskContainsContentItem(version: ContentItemVersionRecord, deskId: string): boolean {
  return matchesDesk(version.section, deskId);
}

export function deskContainsAssignment(assignment: AssignmentRecord, deskId: string): boolean {
  return matchesDesk(assignment.sectionId, deskId) || matchesDesk(assignment.sectionKey, deskId);
}

/** A desk board shows stories and assignments side by side; each keeps its own columns and the type filter narrows to one. */
export function deskBoardConfig(issues: readonly NativeBoardIssue[]): KanbanConfig {
  const storiesConfig = contentItemBoardConfig(issues.filter(issue => issue.kind === "contentItem"));
  const assignmentsConfig = assignmentBoardConfig(issues.filter(issue => issue.kind === "assignment"));
  return {
    ...storiesConfig,
    types: [...(storiesConfig.types ?? []), ...(assignmentsConfig.types ?? [])],
    statuses: [...storiesConfig.statuses, ...assignmentsConfig.statuses],
    categories: storiesConfig.categories,
    workflows: { ...storiesConfig.workflows, ...assignmentsConfig.workflows },
    sort_order: { ...assignmentsConfig.sort_order, ...storiesConfig.sort_order },
  };
}

export function canReadNewsroomBoard(phase: string | undefined): boolean {
  return phase === "ready";
}
