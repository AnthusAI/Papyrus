import { generateClient } from "aws-amplify/data";
import type { Schema } from "../amplify/data/resource";
import type { CopyEditFlagsResult } from "./story-checklist";

export type ContentActionError = { code: string; message: string; line: number | null };

export type DeriveMarkusInput = { frontMatterYaml: string | null; bodyMarkus: string; includeIr?: boolean };
export type SaveItemDraftInput = {
  id: string | null;
  type: string;
  slug: string;
  section: string | null;
  frontMatterYaml: string | null;
  bodyMarkus: string;
  aliases: string[];
  expectedContentHash: string | null;
  /** Records a new draft version of the story instead of correcting the current one in place. */
  newVersion?: boolean;
  changeReason?: string | null;
};

export type DeriveMarkusResult = { ok: true; bodyIrBytes: number; bodyIr?: unknown; errors: [] };
export type SavedItemSummary = {
  id: string;
  contentHash: string;
  status: string;
  slug: string;
  versionNumber: number | null;
};
export type SaveItemDraftResult = { ok: true; item: SavedItemSummary };
export type PublishItemResult = {
  ok: true;
  changed: boolean;
  publishedId: string;
  versionNumber: number | null;
  /** The projection built no page for this Item: its type has no `urls.types` entry and its section no route. Published is recorded; nothing is live. */
  noPublicPage?: boolean;
  /** The Story was live as this type and was published as another: its address moved, and the old one redirects. */
  typeChangedFrom?: string;
  url?: string;
};
export type UnpublishItemResult = { ok: true; changed: boolean };
export type MoveStoryStageInput = { lineageId: string; stage: string; reason?: string | null };
export type MoveStoryStageResult = { ok: true; changed: boolean; stage: string };

/**
 * Sets, changes or clears (`scheduledPublishAt: null`) the time a Story goes live (its newest version at that time): the `schedule` operation of the site's `scheduleItem` mutation
 * (docs/scheduled-publishing.md). `itemId` is the Story's newest version, which the backend checks you read; it pins nothing. Clearing names the Story. The
 * instant is UTC: the console turns the publication-zone time an editor picked into it (lib/story-schedule.ts), so the backend never has to read a wall-clock time.
 */
export type ScheduleStoryInput = { itemId: string; lineageId: string; scheduledPublishAt: string | null };
export type ScheduleStoryResult = {
  ok: true; scheduledPublishAt: string | null; scheduledBy: string | null;
  /** What scheduling will and will not do for this Story (the backend's own words, for example for an unrated Story). */
  notes: string[];
};

/**
 * One scheduled version in the `schedule_list` answer (`story_schedule.ScheduleService.entry`). `state` is the effective state (overdue when the time passed and it
 * has not published); `storedState` is what the row holds (scheduled, publishing or blocked). A Story has one schedule, listed with its newest version.
 */
export type ScheduleEntry = {
  itemId: string; lineageId: string; versionNumber: number | null; title: string;
  state: "scheduled" | "publishing" | "blocked" | "overdue"; storedState: "scheduled" | "publishing" | "blocked";
  scheduledPublishAt: string; scheduledBy: string | null; scheduledAt: string | null;
  /** One-Story reads only: what scheduling will and will not do for the Story's rating, in the backend's words. */
  notes?: string[];
};
/** The `schedule_list` operation of `scheduleItem`: the schedules of one Story (`storyLineageId`), soonest first. */
export type ScheduleListResult = { ok: true; timeZone: string | null; schedules: ScheduleEntry[] };

/**
 * The `schedule_suggest` operation of `scheduleItem`: the next time to schedule a Story, learned from the publication's own history of first publications
 * (`publication_cadence.py`), or `suggestion: null` with the reason when the publication has no history yet. `storyLineageId` leaves that Story's own schedule out.
 */
export type ScheduleSuggestion = { at: string; local: string; label: string; zone: string; publications: number; meanGapHours: number; latestScheduledAt: string | null };
export type ScheduleSuggestResult = { ok: true; suggestion: ScheduleSuggestion | null; reason: string | null; timeZone: string | null };

/** The `schedule_settings` operation of `scheduleItem`: whether scheduling is on and the publication's time zone, which the backend owns (docs/scheduled-publishing.md). */
export type ScheduleZoneResult = { ok: true; enabled: boolean; timeZone: string | null };

export type CreateStoryFromReferenceInput = {
  referenceId: string;
  /** A Story type of the site. Omitted, the site's default type (`storyTypes.default`, else `article`). */
  itemType?: string;
  /** Make another story although this Reference already has one. */
  again?: boolean;
  /** Read only by the local preview, which has no backend to look the Reference up in; the real action ignores it. */
  preview?: { title: string; url: string | null; summary: string | null; imageUrl: string | null; site: string | null };
};
export type ExistingStory = { itemId: string; lineageId: string; title: string; stage: string | null };
export type CreateStoryFromReferenceResult =
  | {
      ok: true;
      created: true;
      itemId: string;
      lineageId: string;
      title: string;
      itemType: string;
      stage: string;
      /** `included`, `none` (the Reference had no summary) or `withheld` (it repeated the source's own words). */
      summary: "included" | "none" | "withheld";
      image: "seeded" | "none" | string;
      imageCredit: string | null;
    }
  | { ok: true; created: false; existing: ExistingStory[]; referenceLineageId: string };

/** A change to one checklist step of a Story (the sub-task Item of that step): done, skipped, not applicable, or open again. With no `state` and a `note` it adds a note to the step and changes nothing else. The backend stamps the signed-in person. */
export type SetStoryStepInput = { lineageId: string; stepKey: string; state?: "open" | "done" | "skipped" | "not_applicable"; reason?: string; note?: string };
export type DismissFindingResult = { ok: true; itemId: string; findingId: string; dismissed: true; reason: string; openFlags: number; open: string[] };
export type SetStoryStepResult = { ok: true; step: { stepKey: string; state: string; changedAt?: string | null } };

export type CaptureAssessment = "complete" | "incomplete" | "incorrect";
export type CorrectReferenceCaptureInput = {
  referenceId: string;
  /** The full corrected or pasted text. */
  text?: string;
  /** The id of a PDF the editor uploaded to this Reference (a ModelAttachment); the server reads its text. Sent instead of `text`. */
  pdfAttachmentId?: string;
  grobid?: Record<string, unknown>;
  /** Required with text; alone it is just a label on the capture. */
  assessment?: CaptureAssessment;
  note?: string;
};
export type CorrectReferenceCaptureResult = { ok: true; referenceId: string; status: string; edits: Array<{ sortKey?: string; via?: string }>; label: unknown; summaryStale: boolean };

/** One enabled language of a published Story's translations, as the Stories operation table's `list_localizations` answers it (src/papyrus_content/story_operations.py). */
export type StoryLanguageRow = {
  language: string;
  request: { state?: string | null; sourceVersionNumber?: number | null; reason?: string | null } | null;
  translation: { lineageId?: string | null; versionId: string; status?: string | null } | null;
  upToDate: boolean;
};
export type ListStoryLanguagesResult = { ok: true; lineageId: string; published: boolean; languages: StoryLanguageRow[] };
/** The address a Story is shared at before it is published, as the Stories operation table's `preview_link` answers it. `url` is null when there is none, and `note` says why. */
export type StoryPreviewLinkResult = { ok: true; lineageId: string; state: "draft-preview" | "published" | "unavailable"; url: string | null; note: string };
export type LocalizeStoryResult = { ok: true; lineageId: string; language: string; request: { id: string; state: string; sourceVersionId: string; sourceVersionNumber: number; automation: string } };

export class ContentActionFailure extends Error {
  readonly errors: ContentActionError[];

  constructor(errors: ContentActionError[]) {
    super(errors.map((error) => error.message).join("; ") || "Content action failed");
    this.name = "ContentActionFailure";
    this.errors = errors;
  }
}

type GraphqlEnvelope = { data?: unknown; errors?: { message?: string }[] | null };

export type ContentActionsTransport = {
  queries: {
    deriveMarkus: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    copyEditFlags: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
  };
  mutations: {
    saveItemDraft: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    publishItem: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    unpublishItem: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    moveStoryStage: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    setStoryStep: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    dismissFinding: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    storyCommand: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    scheduleItem: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    createStoryFromReference: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
    correctReferenceCapture: (args: { input: string }, options: { authMode: "userPool" }) => Promise<GraphqlEnvelope>;
  };
};

const USER_POOL = { authMode: "userPool" } as const;

function parseActionResponse<T>(envelope: GraphqlEnvelope): T {
  if (envelope.errors && envelope.errors.length > 0) {
    throw new Error(envelope.errors.map((error) => error.message ?? "GraphQL error").join("; "));
  }
  const raw = envelope.data;
  const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
  if (!parsed || typeof parsed !== "object") {
    throw new Error("The content action returned no data.");
  }
  const response = parsed as { ok?: boolean; errors?: ContentActionError[] };
  if (response.ok !== true) {
    throw new ContentActionFailure(response.errors ?? []);
  }
  return parsed as T;
}

export function createContentActionsClient(transport: ContentActionsTransport) {
  return {
    async deriveMarkus(input: DeriveMarkusInput): Promise<DeriveMarkusResult> {
      return parseActionResponse(await transport.queries.deriveMarkus({ input: JSON.stringify(input) }, USER_POOL));
    },
    async saveItemDraft(input: SaveItemDraftInput): Promise<SaveItemDraftResult> {
      return parseActionResponse(await transport.mutations.saveItemDraft({ input: JSON.stringify(input) }, USER_POOL));
    },
    /** `approvedRequestId` carries out a person's approval of a publish-gate review request: the function publishes only the very version it names. */
    async publishItem(id: string, approvedRequestId?: string): Promise<PublishItemResult> {
      return parseActionResponse(await transport.mutations.publishItem({ input: JSON.stringify(approvedRequestId ? { id, approvedRequestId } : { id }) }, USER_POOL));
    },
    async correctReferenceCapture(input: CorrectReferenceCaptureInput): Promise<CorrectReferenceCaptureResult> {
      return parseActionResponse(await transport.mutations.correctReferenceCapture({ input: JSON.stringify(input) }, USER_POOL));
    },
    async moveStoryStage(input: MoveStoryStageInput): Promise<MoveStoryStageResult> {
      return parseActionResponse(await transport.mutations.moveStoryStage({ input: JSON.stringify(input) }, USER_POOL));
    },
    async scheduleStory(input: ScheduleStoryInput): Promise<ScheduleStoryResult> {
      const operation = input.scheduledPublishAt === null
        ? { operation: "schedule", arguments: { storyLineageId: input.lineageId, clear: true } }
        : { operation: "schedule", arguments: { itemId: input.itemId, at: input.scheduledPublishAt } };
      const result = parseActionResponse<{ scheduledPublishAt?: string; scheduledBy?: string; notes?: string[] }>(await transport.mutations.scheduleItem({ input: JSON.stringify(operation) }, USER_POOL));
      return { ok: true, scheduledPublishAt: result.scheduledPublishAt ?? null, scheduledBy: result.scheduledBy ?? null, notes: result.notes ?? [] };
    },
    async scheduleList(input: { storyLineageId: string }): Promise<ScheduleListResult> {
      const result = parseActionResponse<{ timeZone?: string | null; schedules?: ScheduleEntry[] }>(await transport.mutations.scheduleItem({ input: JSON.stringify({ operation: "schedule_list", arguments: { storyLineageId: input.storyLineageId } }) }, USER_POOL));
      return { ok: true, timeZone: result.timeZone ?? null, schedules: result.schedules ?? [] };
    },
    async scheduleSuggest(input: { storyLineageId?: string }): Promise<ScheduleSuggestResult> {
      const result = parseActionResponse<{ suggestion?: ScheduleSuggestion | null; reason?: string | null; timeZone?: string | null }>(await transport.mutations.scheduleItem({ input: JSON.stringify({ operation: "schedule_suggest", arguments: input.storyLineageId ? { storyLineageId: input.storyLineageId } : {} }) }, USER_POOL));
      return { ok: true, suggestion: result.suggestion ?? null, reason: result.reason ?? null, timeZone: result.timeZone ?? null };
    },
    async scheduleZone(): Promise<ScheduleZoneResult> {
      const result = parseActionResponse<{ enabled: boolean; timeZone?: string | null }>(await transport.mutations.scheduleItem({ input: JSON.stringify({ operation: "schedule_settings", arguments: {} }) }, USER_POOL));
      return { ok: true, enabled: result.enabled, timeZone: result.timeZone ?? null };
    },
    async setStoryStep(input: SetStoryStepInput): Promise<SetStoryStepResult> {
      return parseActionResponse(await transport.mutations.setStoryStep({ input: JSON.stringify(input) }, USER_POOL));
    },
    /** The flags the Story's copy-edit step waits on: open ones (they ask for a decision) and dismissed ones with their reason. Reads only. */
    async copyEditFlags(lineageId: string): Promise<CopyEditFlagsResult> {
      return parseActionResponse(await transport.queries.copyEditFlags({ input: JSON.stringify({ lineageId }) }, USER_POOL));
    },
    /** Dismisses one flag of a saved version's check with a reason, as the signed-in person: what `papyrus guidelines findings dismiss` does. */
    async dismissFinding(input: { itemId: string; findingId: string; reason: string }): Promise<DismissFindingResult> {
      return parseActionResponse(await transport.mutations.dismissFinding({ input: JSON.stringify(input) }, USER_POOL));
    },
    /** The enabled languages of a Story and where each translation stands: the operation `papyrus stories localizations list` runs, from the Stories operation table. */
    async listStoryLanguages(lineageId: string): Promise<ListStoryLanguagesResult> {
      return parseActionResponse(await transport.mutations.storyCommand({ input: JSON.stringify({ operation: "list_localizations", arguments: { lineageId } }) }, USER_POOL));
    },
    /** Where to send a person to read a Story before it is published, or why there is no address: the operation `papyrus stories preview link` runs. Reads only. */
    async storyPreviewLink(lineageId: string): Promise<StoryPreviewLinkResult> {
      return parseActionResponse(await transport.mutations.storyCommand({ input: JSON.stringify({ operation: "preview_link", arguments: { lineageId } }) }, USER_POOL));
    },
    /** Asks for a translation into one language: the operation `papyrus stories localizations create` runs. It writes the request; the site's runner translates, and nothing is published. */
    async localizeStory(lineageId: string, language: string): Promise<LocalizeStoryResult> {
      return parseActionResponse(await transport.mutations.storyCommand({ input: JSON.stringify({ operation: "localize", arguments: { lineageId, language } }) }, USER_POOL));
    },
    async createStoryFromReference(input: CreateStoryFromReferenceInput): Promise<CreateStoryFromReferenceResult> {
      const { preview: _preview, ...sent } = input;
      return parseActionResponse(await transport.mutations.createStoryFromReference({ input: JSON.stringify(sent) }, USER_POOL));
    },
    async unpublishItem(id: string, approvedRequestId?: string): Promise<UnpublishItemResult> {
      return parseActionResponse(await transport.mutations.unpublishItem({ input: JSON.stringify(approvedRequestId ? { id, approvedRequestId } : { id }) }, USER_POOL));
    },
  };
}

let defaultClient: ReturnType<typeof createContentActionsClient> | null = null;

function contentActionsClient() {
  if (!defaultClient) {
    defaultClient = createContentActionsClient(generateClient<Schema>() as unknown as ContentActionsTransport);
  }
  return defaultClient;
}

export const deriveMarkus = (input: DeriveMarkusInput) => contentActionsClient().deriveMarkus(input);
export const listStoryLanguages = (lineageId: string) => contentActionsClient().listStoryLanguages(lineageId);
export const storyPreviewLink = (lineageId: string) => contentActionsClient().storyPreviewLink(lineageId);
export const localizeStory = (lineageId: string, language: string) => contentActionsClient().localizeStory(lineageId, language);
export const saveItemDraft = (input: SaveItemDraftInput) => contentActionsClient().saveItemDraft(input);
export const publishItem = (id: string, approvedRequestId?: string) => contentActionsClient().publishItem(id, approvedRequestId);
export const createStoryFromReference = (input: CreateStoryFromReferenceInput) => contentActionsClient().createStoryFromReference(input);
export const moveStoryStage = (input: MoveStoryStageInput) => contentActionsClient().moveStoryStage(input);
export const scheduleStory = (input: ScheduleStoryInput) => contentActionsClient().scheduleStory(input);
export const scheduleList = (input: { storyLineageId: string }) => contentActionsClient().scheduleList(input);
export const scheduleSuggest = (input: { storyLineageId?: string }) => contentActionsClient().scheduleSuggest(input);
export const scheduleZone = () => contentActionsClient().scheduleZone();
export const setStoryStep = (input: SetStoryStepInput) => contentActionsClient().setStoryStep(input);
export const copyEditFlags = (lineageId: string) => contentActionsClient().copyEditFlags(lineageId);
export const dismissFinding = (input: { itemId: string; findingId: string; reason: string }) => contentActionsClient().dismissFinding(input);
export const unpublishItem = (id: string, approvedRequestId?: string) => contentActionsClient().unpublishItem(id, approvedRequestId);

export const correctReferenceCapture = (input: CorrectReferenceCaptureInput) => contentActionsClient().correctReferenceCapture(input);
