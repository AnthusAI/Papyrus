/**
 * A Story's localizations on the board (Ryan, 2026-12-12: "each story only exists one time on the board, even if it also has localizations").
 *
 * A language group is one Story told in several languages: its key is the original's lineage id, and every localization is a sibling lineage whose rows carry that
 * key as `languageGroupId` (src/papyrus_content/item_language.py). The original is the group's row whose own lineage is the group; a translation is any row whose
 * group is another lineage. That is read from the rows, never from the shape of an id. The board shows the original as the card and reads each shown card's
 * group in batched requests (aliases of the `languageGroupId + language` index, 25 groups to one request), never a read per card and never a scan.
 */
import { storyNewsroomPath } from "./story-newsroom-address";

/** The group a row names, without a shared backend's tenant prefix. */
function bareGroup(row: { lineageId?: string | null; languageGroupId?: string | null }): string {
  return String(row.languageGroupId || row.lineageId || "").split("#").pop() ?? "";
}

/** Whether a row is a localization of another Story: its language group is another lineage than its own. A row with no group is an original. */
export function isTranslationRow(row: { lineageId?: string | null; languageGroupId?: string | null }): boolean {
  const lineage = String(row.lineageId || "");
  return Boolean(lineage) && bareGroup(row) !== lineage;
}

/** The key a card's group is read by: the stored `languageGroupId` as it is (a shared backend stores it tenant-prefixed, which is also the index key). Null for a row with no group. */
export function languageGroupKey(row: { languageGroupId?: string | null }): string | null {
  return row.languageGroupId ? String(row.languageGroupId) : null;
}

export type LocalizationRow = {
  id: string;
  lineageId: string;
  versionNumber: number;
  versionState?: string | null;
  language?: string | null;
  languageGroupId?: string | null;
  stage?: string | null;
  status?: string | null;
  title?: string | null;
  headline?: string | null;
  slug?: string | null;
  metadata?: unknown;
  updatedAt?: string | null;
  syncState?: string | null;
};

export type StoryLocalization = {
  language: string;
  lineageId: string;
  versionId: string;
  versionNumber: number;
  /** The board stage of the translation's newest version: `published` once it is live, else none. */
  stage: string | null;
  /** What the newest version is: `published`, `draft`, and so on, as stored. */
  status: string;
  /** How the translation stands against its original: current, updating, diverged or conflict. */
  syncState: string | null;
  updatedAt: string | null;
  /** The newsroom address that opens this language's Story. */
  href: string;
};

export const LOCALIZATION_ROW_FIELDS = "id lineageId versionNumber versionState language languageGroupId stage status title headline slug metadata updatedAt syncState";
export const LOCALIZATION_BATCH_SIZE = 25;
const LOCALIZATION_PAGE_LIMIT = 100;

export function isPublishedLocalization(localization: Pick<StoryLocalization, "stage" | "status">): boolean {
  return localization.stage === "published" || localization.status === "published";
}

/** The badge text of one localization: `es ✓ published`, `zh • draft`. */
export function localizationBadgeText(localization: Pick<StoryLocalization, "language" | "stage" | "status">): string {
  return `${localization.language} ${isPublishedLocalization(localization) ? "✓ published" : `• ${localization.status || "draft"}`}`;
}

/**
 * The localizations of one group from the rows its index partition holds (every saved version of every member). Each language is its newest version that is not superseded; the
 * original (the row whose own lineage is the group) is left out, and so is a row with no language. Ordered by language.
 */
export function summarizeLocalizations(rows: readonly LocalizationRow[]): StoryLocalization[] {
  const newest = new Map<string, LocalizationRow>();
  for (const row of rows) {
    if (!row.language || !isTranslationRow(row) || row.versionState === "superseded") continue;
    const current = newest.get(row.lineageId);
    if (!current || row.versionNumber > current.versionNumber) newest.set(row.lineageId, row);
  }
  return [...newest.values()]
    .map(row => ({
      language: row.language as string, lineageId: row.lineageId, versionId: row.id, versionNumber: row.versionNumber,
      stage: row.stage ?? null, status: row.status || "draft", syncState: row.syncState ?? null, updatedAt: row.updatedAt ?? null, href: storyNewsroomPath(row),
    }))
    .sort((left, right) => left.language.localeCompare(right.language));
}

/** One GraphQL request: the given number of groups, each an alias of the language-group index. */
export function localizationsBatchQuery(count: number): string {
  const variables = Array.from({ length: count }, (_, index) => `$g${index}: String!`).join(", ");
  const aliases = Array.from({ length: count }, (_, index) =>
    `r${index}: listItemsByLanguageGroupAndLanguage(languageGroupId: $g${index}, limit: ${LOCALIZATION_PAGE_LIMIT}) { items { ${LOCALIZATION_ROW_FIELDS} } nextToken }`).join("\n  ");
  return `query LocalizationsOfGroups(${variables}) {\n  ${aliases}\n}`;
}

const PAGE_QUERY = `query LocalizationsOfGroupPage($group: String!, $nextToken: String) {
  listItemsByLanguageGroupAndLanguage(languageGroupId: $group, limit: ${LOCALIZATION_PAGE_LIMIT}, nextToken: $nextToken) { items { ${LOCALIZATION_ROW_FIELDS} } nextToken }
}`;

type Connection = { items?: (LocalizationRow | null)[] | null; nextToken?: string | null } | null;
export type LocalizationRequest = (request: { query: string; variables: Record<string, unknown> }) => Promise<Record<string, Connection>>;

/**
 * The localizations of every given group, read in batches of 25 groups to one request. A group whose partition holds more than a page is finished on its own, so each list is
 * complete. The result has a key for every group asked for (an empty list for a Story with no translation).
 */
export async function readLocalizations(request: LocalizationRequest, groups: readonly string[]): Promise<Map<string, StoryLocalization[]>> {
  const unique = [...new Set(groups.filter(Boolean))];
  const found = new Map<string, StoryLocalization[]>();
  for (let offset = 0; offset < unique.length; offset += LOCALIZATION_BATCH_SIZE) {
    const chunk = unique.slice(offset, offset + LOCALIZATION_BATCH_SIZE);
    const data = await request({ query: localizationsBatchQuery(chunk.length), variables: Object.fromEntries(chunk.map((group, index) => [`g${index}`, group])) });
    for (const [index, group] of chunk.entries()) {
      const connection = data[`r${index}`];
      const rows = (connection?.items ?? []).filter(Boolean) as LocalizationRow[];
      let token = connection?.nextToken ?? null;
      while (token) {
        const page = (await request({ query: PAGE_QUERY, variables: { group, nextToken: token } }))["listItemsByLanguageGroupAndLanguage"];
        rows.push(...((page?.items ?? []).filter(Boolean) as LocalizationRow[]));
        token = page?.nextToken ?? null;
      }
      found.set(group, summarizeLocalizations(rows));
    }
  }
  return found;
}

/** The Translate menu's words for one enabled language: its tag and where its translation stands (`es-419 · up to date`, `ja · asked`, `zh-Hans · out of date`). */
export function translateChoiceText(row: { language: string; request: { state?: string | null } | null; translation: { status?: string | null } | null; upToDate: boolean }): string {
  if (row.upToDate) return `${row.language} · up to date`;
  const asked = row.request?.state;
  if (asked === "wanted" || asked === "started" || asked === "waiting") return `${row.language} · asked, in progress`;
  if (row.translation) return `${row.language} · out of date`;
  return row.language;
}
