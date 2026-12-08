import { createHash } from "node:crypto";
import { tenantScopedValue } from "../../../lib/tenant-keys";
import { corpusIdForKey, corpusKeyOf, isCorpusId, ownCorpora } from "../../../lib/tenant-knowledge-keys";

export type EditorialRecord = Record<string, any>;
type Result = { data?: EditorialRecord | EditorialRecord[] | null; errors?: unknown; nextToken?: string | null };
type Model = Record<string, (args: Record<string, any>, options?: Record<string, any>) => Promise<Result>>;
export type EditorialClient = { models: Record<string, Model> };
export type EditorialOptions = {
  publicationKey?: string;
  endpoint: string;
  tenantId?: string;
  sectionId?: string | null;
  storyLineageId?: string | null;
  assignmentId?: string | null;
  maxCharacters?: number | null;
  /** A publication without a current mission or policy record yields missingPublicationDoctrine instead of an error, and a
   * section value that matches no NewsroomSection yields missingSectionConfiguration instead of an error.
   * Only the editorial check asks for this (its rule lane needs neither); more than one current record is still an error. */
  optionalPublicationDoctrine?: boolean | null;
  /** Adds a pointer entry (writing-guidelines, visual-style) for each writing and image style guidelines document the site has, at the publication and at the section. */
  includeGuidelines?: boolean | null;
  readAttachment: (attachment: EditorialRecord) => Promise<string>;
};

function checked(response: Result, operation: string) {
  if (response.errors && (!Array.isArray(response.errors) || response.errors.length)) throw new Error(`${operation}: ${JSON.stringify(response.errors)}`);
  return response;
}

async function pages(client: EditorialClient, model: string, index: string, args: EditorialRecord) {
  const rows: EditorialRecord[] = [];
  let nextToken: string | null | undefined;
  do {
    const response = checked(await client.models[model][index](args, { limit: 100, nextToken }), `read ${model} ${index}`);
    rows.push(...(response.data as EditorialRecord[] ?? []));
    nextToken = response.nextToken;
  } while (nextToken);
  return rows;
}

async function get(client: EditorialClient, model: string, id: string) {
  const row = checked(await client.models[model].get({ id }), `read ${model}`).data as EditorialRecord | null;
  if (!row) throw new Error(`${model} not found: ${id}`);
  return row;
}

const slugOf = (value: string) => value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
const localPart = (id: string) => id.split("#").at(-1) ?? id;

async function allSections(client: EditorialClient) {
  const rows: EditorialRecord[] = [];
  let nextToken: string | null | undefined;
  do {
    const response = checked(await client.models.NewsroomSection.list({ limit: 100, nextToken }), "read NewsroomSection list");
    rows.push(...(response.data as EditorialRecord[] ?? []));
    nextToken = response.nextToken;
  } while (nextToken);
  return rows;
}

/** An item stores its section as an id, a slug or a name; find the NewsroomSection of this publication it means.
 * Order: id (as given, then tenant-scoped), then slug (the id's local part), then name (title or short title).
 * Returns null when nothing matches; two sections matching at the same step is an error. */
async function findSection(client: EditorialClient, value: string, tenantId?: string) {
  const direct = checked(await client.models.NewsroomSection.get({ id: value }), "read NewsroomSection").data as EditorialRecord | null;
  if (direct) return direct;
  if (tenantId) {
    const scoped = checked(await client.models.NewsroomSection.get({ id: tenantScopedValue(tenantId, value) }), "read NewsroomSection").data as EditorialRecord | null;
    if (scoped) return scoped;
  }
  const all = tenantId
    ? await pages(client, "NewsroomSection", "listNewsroomSectionsByTenantAndSortOrder", { tenantId })
    : (await allSections(client)).filter(row => !row.tenantId);
  const wanted = slugOf(value);
  const steps: ((row: EditorialRecord) => boolean)[] = [
    row => slugOf(localPart(String(row.id ?? ""))) === wanted,
    row => [row.title, row.shortTitle].some(name => typeof name === "string" && name.trim().toLowerCase() === value.trim().toLowerCase()),
    row => [row.title, row.shortTitle].some(name => typeof name === "string" && slugOf(name) === wanted),
  ];
  for (const step of steps) {
    const matches = all.filter(step);
    if (matches.length > 1) throw new Error(`Section "${value}" is ambiguous: ${matches.map(row => row.id).join(", ")}.`);
    if (matches.length === 1) return matches[0];
  }
  return null;
}

function tenant(row: EditorialRecord, tenantId?: string) {
  if ((row.tenantId || null) !== (tenantId || null)) throw new Error("Editorial record tenant does not match the configured authoring scope.");
}

function canonical(value: any): any {
  if (Array.isArray(value)) return value.map(canonical);
  if (value !== null && typeof value === "object") return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]));
  return value;
}
function digest(value: string) { return createHash("sha256").update(value, "utf8").digest("hex"); }
function entry(scope: string, kind: string, text: string, record: EditorialRecord) {
  return { scope, kind, text, source: {
    ...Object.fromEntries(["id", "lineageId", "versionNumber", "updatedAt", "contentHash"].map(key => [key, record[key] ?? null])),
    sha256: digest(text),
  } };
}

const GUIDELINE_ENTRIES = [
  { slugWord: "writing", kind: "writing-guidelines", label: "writing guidelines", command: "writing" },
  { slugWord: "visual-style", kind: "visual-style", label: "image style guidelines", command: "image" },
];
const safeDoctrineKey = (value: string) => value.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "topic";

/** The pointer text of one guidelines version: the same words as guidelines/context_entry.py, built from the catalog row alone. */
export function guidelinePointer(label: string, scope: "publication" | "section", command: string, row: EditorialRecord, section: string | null) {
  const where = scope === "publication" ? `The publication's ${label}` : `This section's ${label} (laid over the publication's)`;
  const flag = section ? ` --section ${section}` : "";
  const readWith = command === "image" ? "papyrus images resolve-style" : `papyrus guidelines resolve --kind ${command}${flag}`;
  return `${where} are stored as versioned data: version ${row.versionNumber}, ${row.contentHash}. ` +
    `Read them resolved for this scope with \`${readWith}\`; an agent's context pack carries them in full.`;
}

async function guidelineEntries(client: EditorialClient, options: EditorialOptions, section: string | null, taken: string[]) {
  const found: EditorialRecord[] = [];
  for (const { slugWord, kind, label, command } of GUIDELINE_ENTRIES) {
    for (const scope of ["publication", "section"] as const) {
      if (scope === "section" && !section) continue;
      if (scope === "publication" && taken.includes(kind)) continue;
      const slug = scope === "publication" ? `editorial-doctrine-${slugWord}` : `desk-doctrine-${safeDoctrineKey(section!)}-${slugWord}`;
      const rows = await pages(client, "Item", options.tenantId ? "itemByTenantSlug" : "itemBySlug",
        options.tenantId ? { tenantSlug: tenantScopedValue(options.tenantId, slug) } : { slug });
      const current = rows.filter(row => row.type === "doctrine" && row.status === "private" && row.versionState === "current");
      if (!current.length) continue;
      tenant(current[0], options.tenantId);
      found.push(entry(scope, kind, guidelinePointer(label, scope, command, current[0], scope === "section" ? section : null), current[0]));
    }
  }
  return found;
}

export function buildEditorialContext(publication: EditorialRecord, scope: EditorialRecord, entries: EditorialRecord[], warnings: string[], maxCharacters = 0, missingPublicationDoctrine: string[] = [], missingSectionConfiguration: string[] = []) {
  const lines = [`Editorial context: ${publication.key}`, "Source: cloud",
    "Precedence: publication > section > assignment. Surface conflicts; narrower instructions do not silently override publication policy.",
    "Private operating guidance; not evidence or reader-facing copy."];
  for (const value of entries) lines.push("", `## ${value.scope}: ${value.kind}`, value.text);
  const text = lines.join("\n") + "\n";
  const totalCharacters = Array.from(text).length;
  if (!Number.isInteger(maxCharacters) || maxCharacters < 0) throw new Error("Editorial context budget must be nonnegative.");
  if (maxCharacters && totalCharacters > maxCharacters) throw new Error(`Editorial context budget ${maxCharacters} cannot hold ${totalCharacters} required characters; policy was not truncated.`);
  const payload = { schemaVersion: 1, rendererVersion: "editorial-context/v1", publication, scope, sourceMode: "cloud",
    precedence: ["publication", "section", "assignment"], entries, sources: entries.map(value => value.source), warnings, text, totalCharacters,
    ...(missingPublicationDoctrine.length ? { missingPublicationDoctrine } : {}),
    ...(missingSectionConfiguration.length ? { missingSectionConfiguration } : {}) };
  return { ...payload, contextHash: digest(JSON.stringify(canonical(payload))), resolvedAt: new Date().toISOString() };
}

/** Private source adapter for the same deterministic contract exposed by papyrus guidelines show-editorial-context. */
export async function resolveEditorialContext(client: EditorialClient, options: EditorialOptions) {
  if (!options.endpoint) throw new Error("Explicit publication endpoint is required for hosted editorial context.");
  const corpora = ownCorpora(await pages(client, "KnowledgeCorpus", "listKnowledgeCorporaByRoleAndName", { role: "canonical" }), options.tenantId);
  const requested = options.publicationKey;
  const normalized = requested?.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 140);
  if (corpora.length !== 1 || !isCorpusId(corpora[0].id ?? "") || corpora[0].role !== "canonical" || !corpora[0].name?.trim() ||
      (requested !== undefined && (!normalized || corpora[0].id !== corpusIdForKey(normalized, options.tenantId)))) {
    throw new Error("Requested publication does not match the hosted canonical corpus; missing or ambiguous publication binding.");
  }
  const publication = { key: corpusKeyOf(corpora[0].id), name: corpora[0].name,
    corpusId: corpora[0].id, tenantId: options.tenantId ?? null, endpoint: options.endpoint };
  const entries: EditorialRecord[] = [];
  const warnings: string[] = [];
  const missingPublicationDoctrine: string[] = [];
  let sectionId = options.sectionId || null;
  let requestedSection: string | null = null;
  const missingSectionConfiguration: string[] = [];
  let storyLineageId = options.storyLineageId || null;
  const assignmentId = options.assignmentId || null;
  let assignment: EditorialRecord | undefined;
  if (assignmentId) {
    assignment = await get(client, "Assignment", assignmentId);
    const assignedStory = assignment.itemLineageId;
    if (storyLineageId && assignedStory && storyLineageId !== assignedStory) throw new Error("Requested story conflicts with assignment story lineage.");
    storyLineageId ||= assignedStory || null;
    const assignedSection = assignment.sectionKey || assignment.sectionId;
    if (sectionId && assignedSection && sectionId !== assignedSection) throw new Error("Requested section conflicts with assignment section.");
    sectionId ||= assignedSection || null;
    warnings.push("Assignment policy snapshots are ignored; current publication and section records govern. Surface any conflicting assignment instructions.");
  }
  if (storyLineageId) {
    const versions = await pages(client, "Item", "listItemsByLineageAndVersion", { lineageId: storyLineageId });
    if (!versions.length) throw new Error(`Story not found: ${storyLineageId}`);
    const story = versions.reduce((a, b) => Number(b.versionNumber || 0) > Number(a.versionNumber || 0) ? b : a);
    tenant(story, options.tenantId);
    if (sectionId && story.section && sectionId !== story.section) throw new Error("Requested section conflicts with story section.");
    sectionId ||= story.section || null;
  }
  for (const kind of ["mission", "policy"]) {
    const slug = `editorial-doctrine-${kind}`;
    const rows = await pages(client, "Item", options.tenantId ? "itemByTenantSlug" : "itemBySlug",
      options.tenantId ? { tenantSlug: tenantScopedValue(options.tenantId, slug) } : { slug });
    const current = rows.filter(row => row.type === "doctrine" && row.status === "private" && row.versionState === "current");
    // Checks must not crash on odd doctrine: no record, or more than one current record, means they run without it.
    // The log names the publication and the record count, never any content.
    if (options.optionalPublicationDoctrine && current.length !== 1) {
      console.warn(`Editorial checks run without the publication ${kind} for ${publication.key}: expected exactly one current record, found ${current.length}.`);
      missingPublicationDoctrine.push(kind);
      continue;
    }
    if (current.length !== 1) throw new Error(`Publication ${kind}: expected exactly one current record, found ${current.length}.`);
    const record = current[0];
    tenant(record, options.tenantId);
    const text = record.bodyMarkus ? String(record.bodyMarkus).trim() : (record.body ?? []).map((part: any) => String(part).trim()).filter(Boolean).join("\n\n");
    if (!text) throw new Error(`Required publication ${kind} is empty.`);
    entries.push(entry("publication", kind, text, record));
  }
  if (sectionId) {
    let section: EditorialRecord | null = null;
    try {
      section = await findSection(client, sectionId, options.tenantId);
    } catch (error) {
      // An ambiguous name falls back to publication policies for checks; other callers still need an exact section.
      if (!options.optionalPublicationDoctrine || !/is ambiguous/.test(String((error as Error)?.message))) throw error;
    }
    if (!section && !options.optionalPublicationDoctrine) throw new Error(`NewsroomSection not found: ${sectionId}`);
    if (!section) {
      console.warn(`Editorial checks run without section guidance for ${publication.key}: no single NewsroomSection matches the story's section.`);
      missingSectionConfiguration.push(sectionId); requestedSection = sectionId; sectionId = null;
    }
    else {
    tenant(section, options.tenantId);
    if (section.id !== sectionId) requestedSection = sectionId;
    sectionId = section.id;
    for (const [kind, key] of [["mission", "editorialMission"], ["policy", "editorialPolicy"], ["guidance", "assignmentGuidance"], ["kill criteria", "killCriteria"]]) {
      const text = String(section[key] || "").trim();
      if (text) entries.push(entry("section", kind, text, section));
      else if (kind === "mission" || kind === "policy") warnings.push(`Section ${section.id} intentionally has an empty ${kind} slot; publication doctrine still applies.`);
    }
    }
  }
  if (options.includeGuidelines) {
    const taken = entries.filter(value => value.scope === "publication").map(value => value.kind);
    entries.push(...await guidelineEntries(client, options, sectionId ? localPart(sectionId) : null, taken));
  }
  if (assignment) {
    if (options.tenantId && !storyLineageId && !sectionId) throw new Error("A tenant assignment needs a scoped story or section to establish its publication.");
    const attachments = await pages(client, "ModelAttachment", "listModelAttachmentsByOwnerRoleAndSortKey", { ownerId: assignment.id });
    let foundBrief = false;
    for (const [role, kind] of [["assignment_brief", "brief"], ["assignment_instructions", "instructions"]]) {
      const matching = attachments.filter(row => row.role === role && row.status !== "deleted");
      if (matching.length > 1) throw new Error(`Ambiguous assignment ${kind} attachments.`);
      if (matching.length) {
        const attachment = matching[0];
        if (attachment.ownerKind !== "assignment" || attachment.ownerId !== assignment.id) throw new Error("Assignment attachment owner does not match the requested scope.");
        const text = (await options.readAttachment(attachment)).trim();
        if (!text) throw new Error(`Assignment ${kind} attachment is empty.`);
        entries.push(entry("assignment", kind, text, attachment));
        foundBrief ||= kind === "brief";
      }
    }
    if (!foundBrief && assignment.summary) {
      entries.push(entry("assignment", "brief", assignment.summary, assignment));
      warnings.push("No assignment brief attachment exists; the Assignment summary is supplied as its brief.");
    }
  }
  // requestedSection: the value the caller asked for when it was not the section's id (a slug or name, or nothing matched).
  const scope = { sectionId, storyLineageId, assignmentId, ...(requestedSection ? { requestedSection } : {}) };
  return buildEditorialContext(publication, scope, entries, warnings, options.maxCharacters ?? 0, missingPublicationDoctrine, missingSectionConfiguration);
}

export function assignmentDoctrine(pack: Awaited<ReturnType<typeof resolveEditorialContext>>) {
  return pack.entries.filter(value => value.scope !== "assignment" && !GUIDELINE_ENTRIES.some(guidelines => guidelines.kind === value.kind)).map(value => ({
    scope: value.scope === "section" ? "desk" : "publication", kind: value.kind,
    label: `${value.scope === "section" ? "Section" : "Editorial"} ${value.kind}`,
    slug: value.scope === "section" ? `desk-section-${pack.scope.sectionId}-${value.kind.replaceAll(" ", "-")}` : `editorial-doctrine-${value.kind}`,
    body: [value.text], ...(value.scope === "section" ? { categoryKey: pack.scope.sectionId, categoryLineageId: pack.scope.sectionId } : {}),
  }));
}
