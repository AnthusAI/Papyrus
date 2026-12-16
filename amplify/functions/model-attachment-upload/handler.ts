import { isSharedStack } from "../../../lib/tenant-keys";
import { buildTenantContext, isIamIdentity } from "../shared/tenant-context";
import { createHash } from "node:crypto";
import { DeleteObjectCommand, GetObjectCommand, HeadObjectCommand, PutObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
import { getAmplifyDataClientConfig } from "@aws-amplify/backend/function/runtime";
import { Amplify } from "aws-amplify";
import { generateClient } from "aws-amplify/data";
import type { Schema } from "../../data/resource";
import { CANDIDATE_PICTURE_ROLE, EDITOR_PDF_ROLE, VISUAL_STYLE_OWNER_ID, VISUAL_STYLE_SLUG, assertCandidatePictureUpload, assertEditorPdfUpload, assertVisualUpload, byteLimitForRole, isVisualRole, mediaTypeAllowedForRole } from "./rules";

type CreateUploadHandler = Schema["createModelAttachmentUpload"]["functionHandler"];
type CompleteUploadHandler = Schema["completeModelAttachmentUpload"]["functionHandler"];
type AbortUploadHandler = Schema["abortModelAttachmentUpload"]["functionHandler"];
type CreateDownloadHandler = Schema["createModelAttachmentDownload"]["functionHandler"];
type UploadEvent =
  | Parameters<CreateUploadHandler>[0]
  | Parameters<CompleteUploadHandler>[0]
  | Parameters<AbortUploadHandler>[0]
  | Parameters<CreateDownloadHandler>[0];
type DataClient = ReturnType<typeof generateClient<Schema>>;
type DataClientErrors = Array<{ message?: string | null } | string | null> | null | undefined;

const MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024;
const MAX_GRAPH_EXPORT_ATTACHMENT_BYTES = 512 * 1024 * 1024;
const UPLOAD_EXPIRES_SECONDS = 10 * 60;
const DOWNLOAD_EXPIRES_SECONDS = 10 * 60;
const ALLOWED_OWNER_KINDS = new Set([
  "assignment",
  "assignmentEvent",
  "delivery",
  "item",
  "knowledgeRawPayload",
  "message",
  "publishedItem",
  "procedureRun",
  "procedureVersion",
  "reference",
  "semanticNode",
  "semanticRelation",
]);
const ALLOWED_ROLES = new Set([
  "agent_note",
  "assignment_brief",
  "assignment_instructions",
  "item_body",
  "localization_provenance",   // a translation version's provenance record (src/papyrus_content/localize/record.py)
  "localize_stage",            // a translation run's stored stage results, on the source version (src/papyrus_content/localize/record.py)
  "item_excerpt",
  "see_also",                  // a Story's linked Reference, with its note (src/papyrus_content/story_reporting.py)
  "message_body",
  "metadata",
  "preview",
  "ontology_concept_profile",
  "ontology_relation_explanation",
  "published_item_body",
  "published_item_excerpt",
  "code",
  "graph_export",
  "raw_payload",
  "priming_outcome",
  "priming_attempts",
  "visual_example",
  "visual_negative",
  "image_record",
  "image_candidate_file",
  "run_body",                 // a procedure run's input, normalized input, output and error, one JSON file in S3 (src/papyrus_content/run_bodies.py)
  "delivery_text",            // a Delivery's words, one file in S3 (src/papyrus_content/announcements/deliveries.py)
  "doctrine_document",
  "doctrine_asset",
  "doctrine_files",
  "curation-upload-pdf",
]);
const ALLOWED_MEDIA_TYPES = new Set([
  "application/json",
  "application/gzip",
  "application/x-ndjson",
  "text/csv",
  "text/markdown",
  "text/plain",
  "text/tab-separated-values",
]);

const s3 = new S3Client({});
let clientPromise: Promise<DataClient> | null = null;

export const handler = async (event: UploadEvent) => {
  const fieldName = normalizeRequiredString(event.info?.fieldName ?? (event as { fieldName?: string | null }).fieldName, "fieldName");
  if (fieldName === "createModelAttachmentUpload") return createModelAttachmentUpload(event as Parameters<CreateUploadHandler>[0]);
  if (fieldName === "completeModelAttachmentUpload") return completeModelAttachmentUpload(event as Parameters<CompleteUploadHandler>[0]);
  if (fieldName === "abortModelAttachmentUpload") return abortModelAttachmentUpload(event as Parameters<AbortUploadHandler>[0]);
  if (fieldName === "createModelAttachmentDownload") return createModelAttachmentDownload(event as Parameters<CreateDownloadHandler>[0]);
  throw new Error(`Unsupported model attachment upload action ${fieldName}.`);
};

async function createModelAttachmentUpload(event: Parameters<CreateUploadHandler>[0]) {
  const input = normalizeAttachmentInput(event.arguments);
  const ownerTenant = await assertOwnerExists(input.ownerKind, input.ownerId);
  if (input.role === "agent_note") assertNoteTenant(event.identity, ownerTenant);
  const signLength = input.role === CANDIDATE_PICTURE_ROLE;
  const put = new PutObjectCommand({
    Bucket: payloadBucketName(),
    Key: input.storagePath,
    ContentType: input.mediaType,
    ...(signLength ? { ContentLength: input.byteSize } : {}),
  });
  const uploadUrl = await getSignedUrl(s3, put, { expiresIn: UPLOAD_EXPIRES_SECONDS, ...(signLength ? { signableHeaders: new Set(["content-length"]) } : {}) });
  const expiresAt = new Date(Date.now() + UPLOAD_EXPIRES_SECONDS * 1000).toISOString();
  const requiredHeaders: Record<string, string> = { "content-type": input.mediaType, ...(signLength ? { "content-length": String(input.byteSize) } : {}) };
  return {
    ok: true,
    uploadId: uploadIdFor(input),
    attachmentId: input.id,
    ownerKind: input.ownerKind,
    ownerId: input.ownerId,
    role: input.role,
    sortKey: input.sortKey,
    method: "PUT",
    uploadUrl,
    storagePath: input.storagePath,
    mediaType: input.mediaType,
    byteSize: input.byteSize,
    sha256: input.sha256,
    expiresAt,
    requiredHeaders,
  };
}

async function completeModelAttachmentUpload(event: Parameters<CompleteUploadHandler>[0]) {
  const input = normalizeAttachmentInput(event.arguments);
  assertUploadId(event.arguments.uploadId, input);
  const ownerTenant = await assertOwnerExists(input.ownerKind, input.ownerId);
  if (input.role === "agent_note") assertNoteTenant(event.identity, ownerTenant);
  const head = await s3.send(new HeadObjectCommand({
    Bucket: payloadBucketName(),
    Key: input.storagePath,
    ChecksumMode: "ENABLED",
  }));
  if (typeof head.ContentLength === "number" && head.ContentLength !== input.byteSize) {
    throw new Error(`Uploaded payload size mismatch for ${input.storagePath}: expected ${input.byteSize}, got ${head.ContentLength}.`);
  }
  const actualMediaType = normalizeOptionalString(head.ContentType)?.split(";")[0].trim().toLowerCase() ?? null;
  if (actualMediaType && actualMediaType !== input.mediaType) {
    throw new Error(`Uploaded payload media type mismatch for ${input.storagePath}: expected ${input.mediaType}, got ${actualMediaType}.`);
  }
  if (input.sha256) {
    const actualChecksum = await readObjectSha256(input.storagePath);
    if (actualChecksum !== input.sha256) {
      throw new Error(`Uploaded payload checksum mismatch for ${input.storagePath}.`);
    }
  }
  const now = new Date().toISOString();
  const client = await getDataClient();
  const current = await client.models.ModelAttachment.get({ id: input.id });
  assertNoDataErrors(current.errors, "get ModelAttachment");
  const record = {
    id: input.id,
    ...(input.role === "agent_note" && ownerTenant ? { tenantId: ownerTenant } : {}),
    ...(event.arguments.provenance && input.role === "agent_note" ? {
      provenance: {
        actorKind: "agent", executionMode: event.arguments.provenance.executionMode,
        agentVendor: event.arguments.provenance.agentVendor, agentProduct: event.arguments.provenance.agentProduct,
        modelName: event.arguments.provenance.modelName, modelVersion: event.arguments.provenance.modelVersion,
        modelVersionStatus: event.arguments.provenance.modelVersionStatus,
      },
    } : {}),
    ...(event.arguments.operationId ? { operationId: event.arguments.operationId } : {}),
    ownerKind: input.ownerKind,
    ownerId: input.ownerId,
    ownerLineageId: input.ownerLineageId,
    ownerVersionNumber: input.ownerVersionNumber,
    ownerVersionKey: input.ownerVersionKey,
    role: input.role,
    sortKey: input.sortKey,
    storagePath: input.storagePath,
    filename: input.filename,
    mediaType: input.mediaType,
    byteSize: input.byteSize,
    sha256: input.sha256,
    etag: normalizeOptionalString(head.ETag)?.replace(/^"|"$/g, "") ?? null,
    importRunId: input.importRunId,
    createdAt: current.data?.createdAt ?? now,
    updatedAt: now,
    status: input.status,
  };
  if (current.data) {
    await requireDataResult(client.models.ModelAttachment.update(record), "update ModelAttachment");
  } else {
    await requireDataResult(client.models.ModelAttachment.create(record), "create ModelAttachment");
  }
  return record;
}

async function abortModelAttachmentUpload(event: Parameters<AbortUploadHandler>[0]) {
  const input = normalizeAttachmentInput(event.arguments);
  assertUploadId(event.arguments.uploadId, input);
  const ownerTenant = await assertOwnerExists(input.ownerKind, input.ownerId);
  if (input.role === "agent_note") assertNoteTenant(event.identity, ownerTenant);
  await s3.send(new DeleteObjectCommand({
    Bucket: payloadBucketName(),
    Key: input.storagePath,
  }));
  return {
    ok: true,
    uploadId: event.arguments.uploadId,
    attachmentId: input.id,
    storagePath: input.storagePath,
    status: "aborted",
  };
}

async function createModelAttachmentDownload(event: Parameters<CreateDownloadHandler>[0]) {
  const attachmentId = normalizeRequiredString(event.arguments.attachmentId, "attachmentId");
  const client = await getDataClient();
  const result = await client.models.ModelAttachment.get({ id: attachmentId });
  assertNoDataErrors(result.errors, "get ModelAttachment");
  const attachment = result.data;
  if (!attachment) throw new Error(`ModelAttachment ${attachmentId} was not found.`);
  if (attachment.role === "agent_note") assertNoteTenant(event.identity, attachment.tenantId || undefined);
  const storagePath = normalizeRequiredString(attachment.storagePath, "storagePath");
  if (!storagePath.startsWith("newsroom/payloads/") && !storagePath.startsWith("media/payloads/")) {
    throw new Error(`ModelAttachment ${attachmentId} is not a supported payload attachment.`);
  }
  if (attachment.status && attachment.status !== "active") {
    throw new Error(`ModelAttachment ${attachmentId} is ${attachment.status}, not active.`);
  }
  const get = new GetObjectCommand({
    Bucket: payloadBucketName(),
    Key: storagePath,
  });
  const downloadUrl = await getSignedUrl(s3, get, { expiresIn: DOWNLOAD_EXPIRES_SECONDS });
  return {
    ok: true,
    attachmentId,
    method: "GET",
    downloadUrl,
    storagePath,
    mediaType: normalizeRequiredString(attachment.mediaType, "mediaType"),
    byteSize: attachment.byteSize ?? 0,
    sha256: attachment.sha256 ?? null,
    expiresAt: new Date(Date.now() + DOWNLOAD_EXPIRES_SECONDS * 1000).toISOString(),
    requiredHeaders: {},
  };
}

function assertNoteTenant(identity: unknown, ownerTenant: string | undefined): void {
  if (!isSharedStack()) return;
  const caller = identity as Record<string, unknown> | null;
  if (!ownerTenant || buildTenantContext(caller, { explicitTenant: isIamIdentity(caller) ? ownerTenant : undefined }).tenantId !== ownerTenant) {
    throw new Error("An agent note must belong to the caller's publication.");
  }
}

async function assertOwnerExists(ownerKind: string, ownerId: string): Promise<string | undefined> {
  const client = await getDataClient();
  if (ownerKind === "item" && ownerId === VISUAL_STYLE_OWNER_ID) {
    // The profile is a lineage of Items, so there is no row with this id: its owner exists when the profile has any version.
    const found = await (client.models.Item as any).itemBySlug({ slug: VISUAL_STYLE_SLUG }, { limit: 1 });
    assertNoDataErrors(found.errors, "list the visual style profile");
    if (!found.data?.length) throw new Error("Cannot attach an example picture before the publication has a visual style profile. Save a profile first.");
    return;
  }
  const modelName = ownerModelName(ownerKind);
  const result = await (client.models as any)[modelName].get({ id: ownerId });
  assertNoDataErrors(result.errors, `get ${modelName}`);
  if (!result.data) throw new Error(`Cannot attach payload to missing ${modelName} ${ownerId}.`);
  return result.data.tenantId || undefined;
}

function normalizeAttachmentInput(input: Record<string, unknown>) {
  const ownerKind = normalizeRequiredString(input.ownerKind, "ownerKind");
  if (!ALLOWED_OWNER_KINDS.has(ownerKind)) throw new Error(`Unsupported ModelAttachment ownerKind ${ownerKind}.`);
  const ownerId = normalizeRequiredString(input.ownerId, "ownerId");
  const role = normalizeRequiredString(input.role, "role");
  if (!ALLOWED_ROLES.has(role)) throw new Error(`Unsupported ModelAttachment role ${role}.`);
  const sortKey = normalizeOptionalString(input.sortKey) ?? role;
  const filename = normalizeFilename(input.filename);
  const mediaType = normalizeRequiredString(input.mediaType, "mediaType").toLowerCase();
  if (!mediaTypeAllowedForRole(role, mediaType, ALLOWED_MEDIA_TYPES)) throw new Error(`Unsupported ModelAttachment mediaType ${mediaType} for role ${role}.`);
  const byteSize = normalizeByteSize(input.byteSize, role);
  const sha256 = normalizeSha256(input.sha256);
  if (isVisualRole(role)) assertVisualUpload({ ownerKind, ownerId, role, mediaType, byteSize, sha256, sortKey, filename });
  if (role === EDITOR_PDF_ROLE) assertEditorPdfUpload({ ownerKind, mediaType, byteSize });
  if (role === CANDIDATE_PICTURE_ROLE) assertCandidatePictureUpload({ mediaType, byteSize, sha256 });
  const id = modelAttachmentId(ownerKind, ownerId, role, sortKey);
  const storagePath = modelPayloadStoragePath(ownerKind, ownerId, role, filename);
  return {
    id,
    ownerKind,
    ownerId,
    ownerLineageId: normalizeOptionalString(input.ownerLineageId),
    ownerVersionNumber: normalizeOptionalInteger(input.ownerVersionNumber),
    ownerVersionKey: normalizeOptionalString(input.ownerVersionKey),
    role,
    sortKey,
    storagePath,
    filename,
    mediaType,
    byteSize,
    sha256,
    importRunId: normalizeOptionalString(input.importRunId),
    status: normalizeOptionalString(input.status) ?? "active",
  };
}

function assertUploadId(value: unknown, input: ReturnType<typeof normalizeAttachmentInput>): void {
  const actual = normalizeRequiredString(value, "uploadId");
  const expected = uploadIdFor(input);
  if (actual !== expected) throw new Error("ModelAttachment uploadId does not match the requested attachment slot.");
}

function uploadIdFor(input: ReturnType<typeof normalizeAttachmentInput>): string {
  const fingerprint = [
    input.ownerKind,
    input.ownerId,
    input.role,
    input.sortKey,
    input.filename,
    input.mediaType,
    input.byteSize,
    input.sha256 ?? "",
  ].join("\n");
  return `model-attachment-upload-${createHash("sha256").update(fingerprint).digest("hex").slice(0, 32)}`;
}

function ownerModelName(ownerKind: string): string {
  if (ownerKind === "assignment") return "Assignment";
  if (ownerKind === "assignmentEvent") return "AssignmentEvent";
  if (ownerKind === "delivery") return "Delivery";
  if (ownerKind === "item") return "Item";
  if (ownerKind === "knowledgeRawPayload") return "KnowledgeRawPayload";
  if (ownerKind === "message") return "Message";
  if (ownerKind === "publishedItem") return "PublishedItem";
  if (ownerKind === "procedureRun") return "ProcedureRun";
  if (ownerKind === "procedureVersion") return "ProcedureVersion";
  if (ownerKind === "reference") return "Reference";
  if (ownerKind === "semanticNode") return "SemanticNode";
  if (ownerKind === "semanticRelation") return "SemanticRelation";
  throw new Error(`Unsupported ModelAttachment ownerKind ${ownerKind}.`);
}

async function getDataClient(): Promise<DataClient> {
  if (!clientPromise) {
    clientPromise = (async () => {
      const { resourceConfig, libraryOptions } = await getAmplifyDataClientConfig(process.env as never);
      Amplify.configure(resourceConfig, libraryOptions);
      return generateClient<Schema>();
    })();
  }
  return clientPromise;
}

function payloadBucketName(): string {
  const bucket = process.env.papyrusMedia_BUCKET_NAME
    ?? process.env.PAPYRUS_MEDIA_BUCKET_NAME
    ?? process.env.STORAGE_BUCKET_NAME
    ?? process.env.AMPLIFY_STORAGE_BUCKET_NAME;
  if (!bucket) throw new Error("Missing Papyrus storage bucket environment variable for model payload attachments.");
  return bucket;
}

function modelPayloadStoragePath(ownerKind: string, ownerId: string, role: string, filename: string): string {
  const rootPrefix = ownerKind === "publishedItem" ? "media/payloads" : "newsroom/payloads";
  return `${rootPrefix}/${safeId(ownerKind)}/${safeId(ownerId)}/${safeId(role)}/${filename}`;
}

function modelAttachmentId(ownerKind: string, ownerId: string, role: string, sortKey: string): string {
  return `model-attachment-${safeId(ownerKind)}-${safeId(ownerId)}-${safeId(role)}-${safeId(sortKey)}`;
}

function safeId(value: unknown): string {
  const raw = String(value ?? "payload").trim();
  const normalized = raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "") || "payload";
  if (normalized.length <= 80) return normalized;
  const digest = createHash("sha256").update(raw).digest("hex").slice(0, 12);
  return `${normalized.slice(0, 67).replace(/-+$/g, "")}-${digest}`;
}

function normalizeFilename(value: unknown): string {
  const filename = normalizeRequiredString(value, "filename");
  if (filename.includes("/") || filename.includes("\\") || filename === "." || filename === "..") {
    throw new Error("ModelAttachment filename must be a simple basename.");
  }
  if (!/^[A-Za-z0-9._-]+$/.test(filename)) throw new Error("ModelAttachment filename contains unsupported characters.");
  return filename;
}

function normalizeByteSize(value: unknown, role: string): number {
  const size = Number(value);
  if (!Number.isInteger(size) || size < 0) throw new Error("ModelAttachment byteSize must be a non-negative integer.");
  const maxBytes = byteLimitForRole(role, role === "graph_export" ? MAX_GRAPH_EXPORT_ATTACHMENT_BYTES : MAX_ATTACHMENT_BYTES);
  if (size > maxBytes) throw new Error(`ModelAttachment byteSize exceeds ${maxBytes} bytes for role ${role}.`);
  return size;
}

function normalizeOptionalInteger(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  if (!Number.isInteger(parsed)) throw new Error("Expected integer value.");
  return parsed;
}

function normalizeSha256(value: unknown): string | null {
  const normalized = normalizeOptionalString(value);
  if (!normalized) return null;
  if (!/^[a-f0-9]{64}$/i.test(normalized)) throw new Error("ModelAttachment sha256 must be a 64-character hex digest.");
  return normalized.toLowerCase();
}

async function readObjectSha256(storagePath: string): Promise<string> {
  const result = await s3.send(new GetObjectCommand({
    Bucket: payloadBucketName(),
    Key: storagePath,
  }));
  const hash = createHash("sha256");
  const body = result.Body as AsyncIterable<Uint8Array> | undefined;
  if (!body) return hash.digest("hex");
  for await (const chunk of body) hash.update(chunk);
  return hash.digest("hex");
}

function normalizeRequiredString(value: unknown, label: string): string {
  const normalized = normalizeOptionalString(value);
  if (!normalized) throw new Error(`Missing required ${label}.`);
  return normalized;
}

function normalizeOptionalString(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

async function requireDataResult<T>(promise: Promise<{ data?: T | null; errors?: DataClientErrors }>, context: string): Promise<T | null | undefined> {
  const result = await promise;
  assertNoDataErrors(result.errors, context);
  return result.data;
}

function assertNoDataErrors(errors: DataClientErrors, context: string): void {
  if (Array.isArray(errors) && errors.length) {
    throw new Error(`${context}: ${errors.map((error) => typeof error === "string" ? error : JSON.stringify(error)).join("; ")}`);
  }
}
