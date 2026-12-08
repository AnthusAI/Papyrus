import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import {
  EDITOR_PDF_ROLE,
  MAX_EDITOR_PDF_BYTES,
  MAX_VISUAL_BYTES,
  assertEditorPdfUpload,
  VISUAL_STYLE_OWNER_ID,
  assertVisualUpload,
  byteLimitForRole,
  isVisualRole,
  mediaTypeAllowedForRole,
} from "../amplify/functions/model-attachment-upload/rules";

const SHA = "a".repeat(64);
const good = { ownerKind: "item", ownerId: VISUAL_STYLE_OWNER_ID, role: "visual_example", mediaType: "image/png", byteSize: 200_000, sha256: SHA, sortKey: SHA, filename: `${SHA}.png` };
const general = new Set(["application/json", "text/plain", "text/markdown"]);

// The two new roles take PNG, JPEG and WebP up to 10 MB, stored under the profile's own item.
assert.doesNotThrow(() => assertVisualUpload(good));
assert.doesNotThrow(() => assertVisualUpload({ ...good, role: "visual_negative", mediaType: "image/jpeg", filename: `${SHA}.jpg` }));
assert.doesNotThrow(() => assertVisualUpload({ ...good, mediaType: "image/webp", filename: `${SHA}.webp`, byteSize: MAX_VISUAL_BYTES }));
assert.ok(isVisualRole("visual_example") && isVisualRole("visual_negative") && !isVisualRole("metadata"));

// Wrong type, too big, no hash: refused in plain words.
assert.throws(() => assertVisualUpload({ ...good, mediaType: "image/svg+xml", filename: `${SHA}.svg` }), /PNG, JPEG or WebP/);
assert.throws(() => assertVisualUpload({ ...good, mediaType: "image/gif", filename: `${SHA}.gif` }), /PNG, JPEG or WebP/);
assert.throws(() => assertVisualUpload({ ...good, byteSize: MAX_VISUAL_BYTES + 1 }), /10 MB/);
assert.throws(() => assertVisualUpload({ ...good, sha256: null }), /sha256/);

// The file is stored once, named by its hash, and only under the profile; never under a published item.
assert.throws(() => assertVisualUpload({ ...good, sortKey: "other" }), /sortKey/);
assert.throws(() => assertVisualUpload({ ...good, filename: "cover.png" }), /filename/);
assert.throws(() => assertVisualUpload({ ...good, ownerKind: "publishedItem" }), /visual style profile/);
assert.throws(() => assertVisualUpload({ ...good, ownerId: "item-some-story-v1" }), /visual style profile/);

// Images open only for the visual roles; the cap changes only for them.
assert.equal(mediaTypeAllowedForRole("visual_example", "image/png", general), true);
assert.equal(mediaTypeAllowedForRole("visual_example", "application/json", general), false);
assert.equal(mediaTypeAllowedForRole("metadata", "image/png", general), false);
assert.equal(mediaTypeAllowedForRole("metadata", "application/json", general), true);
assert.equal(mediaTypeAllowedForRole("image_candidate_file", "image/png", general), true);
assert.equal(mediaTypeAllowedForRole("image_candidate_file", "image/svg+xml", general), false);
assert.equal(mediaTypeAllowedForRole("image_record", "application/json", general), true);
assert.equal(mediaTypeAllowedForRole("image_record", "image/png", general), false);
// Guideline documents are JSON; the files they name are raw bytes; neither takes pictures.
assert.equal(mediaTypeAllowedForRole("doctrine_document", "application/json", general), true);
assert.equal(mediaTypeAllowedForRole("doctrine_document", "image/png", general), false);
assert.equal(mediaTypeAllowedForRole("doctrine_files", "text/markdown", general), true);
assert.equal(mediaTypeAllowedForRole("doctrine_files", "image/png", general), false);
assert.equal(mediaTypeAllowedForRole("doctrine_asset", "application/octet-stream", general), true);
assert.equal(mediaTypeAllowedForRole("doctrine_asset", "application/json", general), false);
assert.equal(mediaTypeAllowedForRole("metadata", "application/octet-stream", general), false);
assert.equal(byteLimitForRole("doctrine_document", 25 * 1024 * 1024), 25 * 1024 * 1024);
assert.equal(byteLimitForRole("visual_example", 25 * 1024 * 1024), MAX_VISUAL_BYTES);
assert.equal(byteLimitForRole("metadata", 25 * 1024 * 1024), 25 * 1024 * 1024);

// An editor's PDF for a Reference: application/pdf only, Reference owners only, up to the 8 MB the capture reader takes; no other role takes PDFs.
assert.equal(EDITOR_PDF_ROLE, "curation-upload-pdf", "the role the newsroom's Upload PDF and correctReferenceCapture use");
assert.equal(mediaTypeAllowedForRole(EDITOR_PDF_ROLE, "application/pdf", general), true);
assert.equal(mediaTypeAllowedForRole(EDITOR_PDF_ROLE, "text/plain", general), false);
assert.equal(mediaTypeAllowedForRole(EDITOR_PDF_ROLE, "image/png", general), false);
assert.equal(mediaTypeAllowedForRole("metadata", "application/pdf", general), false);
assert.equal(mediaTypeAllowedForRole("raw_payload", "application/pdf", general), false);
assert.equal(byteLimitForRole(EDITOR_PDF_ROLE, 25 * 1024 * 1024), MAX_EDITOR_PDF_BYTES);
assert.equal(MAX_EDITOR_PDF_BYTES, 8_000_000);
const paywalledArticlePdf = { ownerKind: "reference", mediaType: "application/pdf", byteSize: 7_415_848 };
assert.doesNotThrow(() => assertEditorPdfUpload(paywalledArticlePdf));
assert.doesNotThrow(() => assertEditorPdfUpload({ ...paywalledArticlePdf, byteSize: MAX_EDITOR_PDF_BYTES }));
assert.throws(() => assertEditorPdfUpload({ ...paywalledArticlePdf, byteSize: MAX_EDITOR_PDF_BYTES + 1 }), /larger than we read \(8 MB\)/);
assert.throws(() => assertEditorPdfUpload({ ...paywalledArticlePdf, ownerKind: "item" }), /belongs to a Reference/);
assert.throws(() => assertEditorPdfUpload({ ...paywalledArticlePdf, mediaType: "text/plain" }), /must be a PDF/);

// The function applies these rules and registers the roles; items keep the private newsroom prefix.
const source = readFileSync(join(process.cwd(), "amplify/functions/model-attachment-upload/handler.ts"), "utf8");
assert.match(source, /"visual_example",\s*\n\s*"visual_negative",/);
assert.match(source, /"doctrine_document",\s*\n\s*"doctrine_asset",\s*\n\s*"doctrine_files",\n/, "guideline documents and their files are accepted roles");
assert.match(source, /assertVisualUpload\(/);
assert.match(source, /"curation-upload-pdf",/, "the editor's PDF upload is an accepted role");
assert.match(source, /if \(role === EDITOR_PDF_ROLE\) assertEditorPdfUpload\(/);
assert.match(source, /ownerKind === "publishedItem" \? "media\/payloads" : "newsroom\/payloads"/, "only published items are stored under the public prefix");

console.log("model attachment visual roles: ok");
