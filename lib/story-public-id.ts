import { Sha256 } from "@aws-crypto/sha256-js";

/**
 * The public id of a Story: the short, stable address segment of a site whose Stories live at `/<type base>/<id>/<slug>/`.
 *
 * Computed, never stored: the first eight hex characters of the SHA-256 of the Story's language group (the primary Story's lineage id; a Story of its own is its own
 * group), or of its lineage when the row has no group. Every version of a Story and every translation shares it. A person may pin another with `metadata.publicId`
 * (exactly 8 lowercase hex characters, the one length the edge routes). `src/papyrus_content/story_public_id.py` is the Python twin; scripts/fixtures/story-public-id-cases.json holds the cases both run.
 * Runs in the browser and on the server alike (a synchronous SHA-256 from @aws-crypto/sha256-js), so the console builds newsroom links with it.
 */
export const PUBLIC_ID_LENGTH = 8;
const OVERRIDE_SHAPE = /^[0-9a-f]{8}$/;

export type PublicIdRow = {
  id?: string | null;
  lineageId?: string | null;
  itemLineageId?: string | null;
  languageGroupId?: string | null;
  /** The row's metadata: an object, or the JSON text AppSync stores it as. */
  metadata?: unknown;
};

export class PublicIdError extends Error {}

export function computedPublicId(groupOrLineageId: string): string {
  if (!groupOrLineageId) {
    throw new PublicIdError("A Story's public id comes from its language group or lineage id, and this Story has neither.");
  }
  const hash = new Sha256();
  hash.update(new TextEncoder().encode(groupOrLineageId));
  return Array.from(hash.digestSync(), (byte) => byte.toString(16).padStart(2, "0")).join("").slice(0, PUBLIC_ID_LENGTH);
}

/** `metadata.publicId` when it is set, validated; null when it is not. */
/** Whether a text is a public id as the newsroom and the edge read it: exactly 8 lowercase hex characters. */
export function isPublicId(value: string | null | undefined): boolean {
  return OVERRIDE_SHAPE.test(value ?? "");
}

export function checkedOverride(value: unknown): string | null {
  if (value === null || value === undefined || value === "") return null;
  const text = String(value);
  if (!OVERRIDE_SHAPE.test(text)) throw new PublicIdError(`metadata.publicId must be exactly 8 lowercase hex characters (no more, no fewer, no capitals), not ${JSON.stringify(text)}.`);
  return text;
}

function metadataOf(row: PublicIdRow): Record<string, unknown> {
  let value = row.metadata;
  if (typeof value === "string") value = value.trim() ? JSON.parse(value) : {};
  return value !== null && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

/** A stored `languageGroupId` without its tenant prefix (`<tenant>#<lineage>`), as `bare_group_id` does in Python. */
export function bareGroupId(value: string | null | undefined, tenantId?: string | null): string | null {
  if (!value) return null;
  const prefix = tenantId ? `${tenantId}#` : "";
  return prefix && value.startsWith(prefix) ? value.slice(prefix.length) : value;
}

/** The public id of an Item or PublishedItem row: its override, else the hash of its language group (without the tenant prefix) or lineage id. */
export function storyPublicId(row: PublicIdRow, tenantId?: string | null): string {
  const group = bareGroupId(row.languageGroupId, tenantId) || row.itemLineageId || row.lineageId || row.id || "";
  return checkedOverride(metadataOf(row).publicId) ?? computedPublicId(group);
}
