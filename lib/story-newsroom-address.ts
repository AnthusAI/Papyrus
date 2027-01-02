import { isPublicId, storyPublicId } from "./story-public-id";

/**
 * A Story's newsroom address (Ryan, 2026-12-11; epic PPY-8b3eb5, PPY-7800ce, PPY-b6aa31).
 *
 * `/newsroom/stories/<public id>` opens the Story's current version, whatever it is when the link is followed. The id is the same eight hex
 * characters as the Story's public address, claimed when the Story is created, so a draft has its link from its first day and no two Stories
 * share one. Nothing in the address is the slug or the item id, so slug edits break nothing. A translation adds its language
 * (`/newsroom/stories/<id><language>/`), and `.../versions/<n>/` is one exact version, whose page says when a newer version exists.
 * `src/papyrus_content/console_links.py` (`story_newsroom_path`) builds the same paths for the CLI and the agents.
 */
export const STORY_ADDRESS_BASE = "/newsroom/stories";

export type StoryAddressRow = {
  id?: string | null;
  lineageId?: string | null;
  languageGroupId?: string | null;
  language?: string | null;
  metadata?: unknown;
};

export type StoryAddress = { publicId: string; language: string | null; version: number | null };

const LANGUAGE_SHAPE = /^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$/;

/** The group a claim names for a row: its language group (a tenant prefix is not part of it), else its lineage. */
function groupOf(row: StoryAddressRow): { group: string; lineage: string } {
  const lineage = String(row.lineageId || row.id || "");
  const group = String(row.languageGroupId || lineage).split("#").pop() ?? "";
  return { group, lineage };
}

/** The Story's newsroom path: its current version. No trailing slash, the console's own URL form (Next.js answers `/x/` with a redirect to `/x`). */
export function storyNewsroomPath(row: StoryAddressRow): string {
  const { group, lineage } = groupOf(row);
  const publicId = storyPublicId({ lineageId: group, metadata: row.metadata });
  const language = group && lineage && group !== lineage && row.language ? `/${encodeURIComponent(row.language)}` : "";
  return `${STORY_ADDRESS_BASE}/${publicId}${language}`;
}

/** One exact version of the Story. */
export function storyVersionPath(row: StoryAddressRow, versionNumber: number): string {
  return `${storyNewsroomPath(row)}/versions/${versionNumber}`;
}

/** The current-version path of a parsed address (its version, if any, left off). */
export function storyAddressPath(address: StoryAddress): string {
  return `${STORY_ADDRESS_BASE}/${address.publicId}${address.language ? `/${encodeURIComponent(address.language)}` : ""}`;
}

/** The address a route was asked for, from the segments after `/newsroom/stories/`; null when it is not a Story address. */
export function parseStoryAddress(segments: readonly string[]): StoryAddress | null {
  const parts = segments.map((part) => decodeURIComponent(part)).filter(Boolean);
  const [publicId, ...rest] = parts;
  if (!publicId || !isPublicId(publicId)) return null;
  let language: string | null = null;
  if (rest.length && rest[0] !== "versions") {
    if (!LANGUAGE_SHAPE.test(rest[0])) return null;
    language = rest.shift() ?? null;
  }
  if (!rest.length) return { publicId, language, version: null };
  if (rest.length === 2 && rest[0] === "versions" && /^[1-9][0-9]{0,5}$/.test(rest[1])) return { publicId, language, version: Number(rest[1]) };
  return null;
}
