import { MAX_PICTURE_BYTES } from "../../../lib/images/picture-limits";

// What the attachment upload accepts for the visual style profile's example pictures (design: project/wiki/image-toolchain.md section 5.8).
// Pure rules with no AWS in them, so a test can run them without a backend. The handler applies them next to its general checks.

export const VISUAL_ROLES = new Set(["visual_example", "visual_negative"]);
// The profile is one Item lineage; the examples are owned by it, not by one of its versions, so the same picture is one row however often the profile changes.
export const VISUAL_STYLE_OWNER_ID = "item-editorial-doctrine-visual-style";
export const VISUAL_STYLE_SLUG = "editorial-doctrine-visual-style";
export const MAX_VISUAL_BYTES = MAX_PICTURE_BYTES; // the one picture limit, with the measurement behind it (lib/images/picture-limits.ts); the general cap is 25 MB
// Providers take raster images, so SVG is not accepted.
export const VISUAL_MEDIA_TYPES: Record<string, string> = { "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp" };

// A picture kept with its round (src/papyrus_content/images/candidate_store.py PICTURE_ROLE): a generated one, or one an editor or an agent brought in (images uploads create).
// It takes the Story-picture set of src/papyrus_content/story_images.py, SVG included (an editor's own upload; a stranger's SVG from a web address is refused by the fetch, not here),
// the one picture size limit, and always a sha256: the same picture is one file.
export const CANDIDATE_PICTURE_ROLE = "image_candidate_file";
export const CANDIDATE_MEDIA_TYPES: Record<string, string> = {
  "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp", "image/avif": "avif", "image/svg+xml": "svg",
};

// Guideline documents (src/papyrus_content/guidelines/store.py ROLE and ASSET_ROLE): the document is one JSON file, so it takes the general types and the general cap;
// a file the document names (a design system's font) is bytes of no declared type, so it takes application/octet-stream and nothing else.
export const DOCTRINE_DOCUMENT_ROLE = "doctrine_document";
export const DOCTRINE_ASSET_ROLE = "doctrine_asset";
// The writing guidelines are a set of guideline files, one Markdown file each (store.py FILES_ROLE): general text types, general cap.
export const DOCTRINE_FILES_ROLE = "doctrine_files";
export const OCTET_STREAM_ROLES = new Set([DOCTRINE_ASSET_ROLE]);
export const OCTET_STREAM_MEDIA_TYPE = "application/octet-stream";

// An editor's PDF for a Reference, kept with the Reference figures and all; its text becomes the capture. The newsroom's Upload PDF
// (components/reference-capture-client.ts) and correctReferenceCapture (src/papyrus_content/reference_curation_store.py) use this role,
// and the byte ceiling matches the largest PDF correctReferenceCapture reads.
export const EDITOR_PDF_ROLE = "curation-upload-pdf";
export const PDF_MEDIA_TYPE = "application/pdf";
export const MAX_EDITOR_PDF_BYTES = 8_000_000;

export function isVisualRole(role: string): boolean {
  return VISUAL_ROLES.has(role);
}

export type VisualInput = { ownerKind: string; ownerId: string; role: string; mediaType: string; byteSize: number; sha256: string | null; sortKey: string; filename: string };

/** Throws a plain-words error when a visual role's upload breaks a rule. Other roles are not touched here. */
export function assertVisualUpload(input: VisualInput): void {
  if (input.ownerKind !== "item" || input.ownerId !== VISUAL_STYLE_OWNER_ID) {
    throw new Error(`Example pictures belong to the visual style profile (item ${VISUAL_STYLE_OWNER_ID}).`);
  }
  if (!(input.mediaType in VISUAL_MEDIA_TYPES)) throw new Error("Example pictures must be PNG, JPEG or WebP.");
  if (input.byteSize > MAX_VISUAL_BYTES) throw new Error("Example pictures must be 10 MB or smaller.");
  if (!input.sha256) throw new Error("Example pictures need a sha256, which names the stored file so the same picture is kept once.");
  if (input.sortKey !== input.sha256) throw new Error("An example picture's sortKey must be its sha256.");
  const expected = `${input.sha256}.${VISUAL_MEDIA_TYPES[input.mediaType]}`;
  if (input.filename !== expected) throw new Error(`An example picture's filename must be ${expected}.`);
}

export type CandidatePictureInput = { mediaType: string; byteSize: number; sha256: string | null };

/** Throws a plain-words error when a candidate picture's upload breaks a rule. The stored bytes are checked again at completion and by the picture checks that follow it. */
export function assertCandidatePictureUpload(input: CandidatePictureInput): void {
  if (!(input.mediaType in CANDIDATE_MEDIA_TYPES)) throw new Error("A picture must be PNG, JPEG, GIF, WebP, AVIF or SVG.");
  if (input.byteSize < 1 || input.byteSize > MAX_PICTURE_BYTES) throw new Error(`A picture must be between 1 byte and ${MAX_PICTURE_BYTES / (1024 * 1024)} MB.`);
  if (!input.sha256) throw new Error("A picture needs a sha256, which names the stored file so the same picture is kept once.");
}

export type EditorPdfInput = { ownerKind: string; mediaType: string; byteSize: number };

/** Throws a plain-words error when an editor's PDF upload breaks a rule: a PDF, owned by a Reference, no larger than the reader takes. */
export function assertEditorPdfUpload(input: EditorPdfInput): void {
  if (input.ownerKind !== "reference") throw new Error("An uploaded PDF belongs to a Reference.");
  if (input.mediaType !== PDF_MEDIA_TYPE) throw new Error("The uploaded file must be a PDF.");
  if (input.byteSize > MAX_EDITOR_PDF_BYTES) throw new Error(`That PDF is larger than we read (${MAX_EDITOR_PDF_BYTES / 1_000_000} MB). Paste the text instead.`);
}

/** The image media types are for the visual roles and candidate pictures only; no other role may start taking pictures. Guideline asset files take raw bytes only.
 * PDFs are for the editor's PDF upload only. */
export function mediaTypeAllowedForRole(role: string, mediaType: string, generalTypes: Set<string>): boolean {
  if (OCTET_STREAM_ROLES.has(role)) return mediaType === OCTET_STREAM_MEDIA_TYPE;
  if (role === EDITOR_PDF_ROLE) return mediaType === PDF_MEDIA_TYPE;
  if (role === CANDIDATE_PICTURE_ROLE) return mediaType in CANDIDATE_MEDIA_TYPES;
  return isVisualRole(role) ? mediaType in VISUAL_MEDIA_TYPES : generalTypes.has(mediaType);
}

/** Image files and editor PDFs have their own caps; every other role keeps the general one. */
export function byteLimitForRole(role: string, general: number): number {
  if (role === EDITOR_PDF_ROLE) return MAX_EDITOR_PDF_BYTES;
  return isVisualRole(role) || role === CANDIDATE_PICTURE_ROLE ? MAX_PICTURE_BYTES : general;
}
