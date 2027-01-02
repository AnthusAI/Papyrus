import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { PutObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
import { MAX_PICTURE_BYTES } from "../lib/images/picture-limits";
import {
  CANDIDATE_MEDIA_TYPES,
  CANDIDATE_PICTURE_ROLE,
  assertCandidatePictureUpload,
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
assert.equal(mediaTypeAllowedForRole("image_candidate_file", "image/svg+xml", general), true, "an editor's own SVG upload is allowed (PPY-99b0d1)");
assert.equal(mediaTypeAllowedForRole("image_record", "image/svg+xml", general), false);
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

// A candidate picture (images uploads create): the Story-picture set, SVG included, the one picture size limit, always a sha256.
assert.equal(MAX_VISUAL_BYTES, MAX_PICTURE_BYTES, "one picture limit for the example pictures and the candidate pictures");
for (const mediaType of ["image/png", "image/jpeg", "image/gif", "image/webp", "image/avif", "image/svg+xml"]) {
  assert.equal(mediaTypeAllowedForRole(CANDIDATE_PICTURE_ROLE, mediaType, general), true, mediaType);
  assert.doesNotThrow(() => assertCandidatePictureUpload({ mediaType, byteSize: 2 * 1024 * 1024, sha256: SHA }));
}
assert.deepEqual(Object.keys(CANDIDATE_MEDIA_TYPES).length, 6);
assert.equal(mediaTypeAllowedForRole(CANDIDATE_PICTURE_ROLE, "application/pdf", general), false);
assert.equal(mediaTypeAllowedForRole(CANDIDATE_PICTURE_ROLE, "text/plain", general), false);
assert.equal(byteLimitForRole(CANDIDATE_PICTURE_ROLE, 25 * 1024 * 1024), MAX_PICTURE_BYTES);
assert.throws(() => assertCandidatePictureUpload({ mediaType: "application/pdf", byteSize: 100, sha256: SHA }), /PNG, JPEG, GIF, WebP, AVIF or SVG/);
assert.throws(() => assertCandidatePictureUpload({ mediaType: "image/png", byteSize: MAX_PICTURE_BYTES + 1, sha256: SHA }), /10 MB/);
assert.throws(() => assertCandidatePictureUpload({ mediaType: "image/png", byteSize: 100, sha256: null }), /sha256/);
assert.match(source, /if \(role === CANDIDATE_PICTURE_ROLE\) assertCandidatePictureUpload\(/);

// The address is signed for the stated length: the storage service refuses a body of another length, and a PUT without that header is refused.
const signer = new S3Client({ region: "us-east-1", credentials: { accessKeyId: "test", secretAccessKey: "test" } });
void (async () => {
const signed = await getSignedUrl(signer, new PutObjectCommand({ Bucket: "private-bucket", Key: "newsroom/payloads/item/x/image_candidate_file/a.png", ContentType: "image/png", ContentLength: 2_097_152 }),
  { expiresIn: 600, signableHeaders: new Set(["content-length"]) });
const signedHeaders = new URL(signed).searchParams.get("X-Amz-SignedHeaders") ?? "";
assert.ok(signedHeaders.split(";").includes("content-length"), `content-length is a signed header (${signedHeaders})`);
assert.equal(new URL(signed).searchParams.get("X-Amz-Expires"), "600", "ten minutes");
assert.match(source, /signableHeaders: new Set\(\["content-length"\]\)/);

console.log("model attachment visual roles: ok");
})();
